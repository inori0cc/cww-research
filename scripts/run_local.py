"""Prepare exact local run identities and execute bounded, resumable AP2 batches."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import re
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from application.ap2 import file_sha, load_inputs, verify_preparation, write_json
from application.llm_ap2 import collect, read_events
from local_backend import LocalMLXBackend


def now():
    return datetime.now(timezone.utc).isoformat()


def permit_for(phase, run_label=None, prepared_dir=None):
    identity = json.loads((ROOT / "runtime/model_identity.json").read_text())
    prepared_dir = Path(prepared_dir or ROOT / "data/application/ap2_v2")
    preparation = verify_preparation(prepared_dir)
    records = load_inputs(prepared_dir)
    if phase == "pilot":
        ids = ["dev_complete_05:semantic:None", "dev_coarse_stable_01:semantic:None",
               "dev_coarse_variable_01:semantic:None", "dev_missing_corrected_02:semantic:None",
               "dev_boundary_02:text:0", "dev_missing_corrected_03:text:1"]
    else:
        # Primary structured comparison is completed before the registered text variants.
        ids = [r["record_id"] for mode in ("semantic", "text") for r in records if r["mode"] == mode]
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(ROOT / identity["model_directory"], local_files_only=True)
    template = tokenizer.chat_template
    if not isinstance(template, str):
        raise ValueError("A single pinned chat template is required")
    files = ["scripts/local_backend.py", "scripts/run_local.py", "runtime/requirements-lock.txt",
             "runtime/model_expected_files.json", "runtime/model_identity.json",
             "docs/APPLICATION_PROTOCOL.md", "docs/AP2_OUTPUT_REQUIREMENTS.md"]
    packages = ["mlx", "mlx-lm", "transformers", "numpy", "huggingface-hub", "tokenizers"]
    return {
        "scope": "application_AP2", "phase": phase,
        "authorization": {"authorized": True, "source": "explicit_cli_invocation",
            "reference": "Explicit invocation of the course project local experiment command"},
        "identity_verified_by": "agent", "model_id": identity["model_id"],
        "model_revision": identity["model_revision"], "method_id": "qwen_ap2_" + (run_label or phase),
        "backend": "local_offline_mlx", "model_file_sha256": identity["files_sha256"]["model.safetensors"],
        "model_manifest_sha256": identity["model_file_sha256"],
        "tokenizer_sha256": identity["files_sha256"]["tokenizer.json"],
        "chat_template_sha256": hashlib.sha256(template.encode()).hexdigest(),
        "runtime_files_sha256": {p: file_sha(ROOT / p) for p in files},
        "runtime_dependencies": {"python": platform.python_version(), **{p: version(p) for p in packages}},
        "inputs_sha256": preparation["inputs_sha256"], "intended_ids": ids,
        "prepared_directory": str(prepared_dir.relative_to(ROOT)),
        "temperature": 0, "seed": 20261211, "max_new_tokens": 512,
        "context_window_tokens": 32768, "max_generations": 48,
        "generation_timeout_seconds": 180, "case_timeout_seconds": 900,
        "no_history_truncation": True, "no_automatic_failed_retry": True,
    }


def ledger_append(record):
    path = ROOT / "runtime/execution_ledger.jsonl"
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        stream.flush()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=("pilot", "main"), required=True)
    parser.add_argument("--run-label", help="Separate replication identity; never replaces an earlier observation")
    parser.add_argument("--prepared", type=Path, default=ROOT / "data/application/ap2_v2")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--chunks", type=int, default=1)
    parser.add_argument("--max-seconds", type=int, default=900)
    args = parser.parse_args()
    if args.chunks < 1 or not 181 <= args.max_seconds <= 900:
        parser.error("Positive chunks and a batch limit of 181–900 seconds are required")
    label = args.run_label or args.phase
    if not re.fullmatch(r"[a-z0-9_-]+", label):
        parser.error("Run labels use only lowercase letters, digits, underscores or hyphens")
    permit_path = ROOT / "runtime" / f"permit_{label}.json"
    prepared_dir = args.prepared if args.prepared.is_absolute() else ROOT / args.prepared
    proposed = permit_for(args.phase, label, prepared_dir)
    if permit_path.exists():
        if json.loads(permit_path.read_text()) != proposed:
            raise RuntimeError("Frozen runtime permit differs; retain this run and register a separately named revision")
    else:
        write_json(permit_path, proposed)
    if args.prepare_only:
        print(json.dumps({"permit": str(permit_path), "phase": args.phase, "intended": len(proposed["intended_ids"])}), flush=True)
        return
    outdir = ROOT / "results/application/AP2" / proposed["method_id"]
    ledger = ROOT / "runtime/execution_ledger.jsonl"
    entries = [json.loads(l) for l in ledger.read_text().splitlines()] if ledger.exists() else []
    starts = {e["invocation"] for e in entries if e["event"] == "start"}
    ends = {e["invocation"] for e in entries if e["event"] == "end"}
    if starts - ends:
        raise RuntimeError("An earlier runtime invocation has no final ledger event; audit its termination before continuing")
    spent = sum(e.get("seconds", 0.) for e in entries if e["event"] == "end")
    allowance = json.loads((ROOT / "campaign.json").read_text())["campaign_allowance"]["local_compute_wall_seconds_max"]
    remaining = allowance - spent
    if remaining < 181:
        raise RuntimeError("The registered campaign compute allocation is exhausted")
    invocation = uuid.uuid4().hex
    started = time.monotonic()
    ledger_append({"event": "start", "invocation": invocation, "phase": args.phase, "at_utc": now(),
                   "remaining_allocation_seconds": remaining})
    status = "interrupted"
    try:
        backend = LocalMLXBackend(ROOT)
        print(json.dumps({"event": "model_loaded", "seconds": backend.loading_seconds,
                          "phase": args.phase, "model_revision": proposed["model_revision"]}), flush=True)
        for batch in range(args.chunks):
            remaining_now = remaining - (time.monotonic() - started)
            if remaining_now < 181:
                status = "allocation_exhausted"
                break
            summary = collect(permit_path, limit=args.limit, token_counter=backend.token_counter,
                              transport=backend.transport, outdir=outdir, prepared_dir=prepared_dir,
                              max_seconds=min(args.max_seconds, remaining_now))
            events = read_events(outdir / "events.jsonl")
            completed = [e for e in events if e["event"] == "completed"]
            print(json.dumps({"event": "batch_finished", "batch": batch, **summary,
                              "completed": len(completed), "statuses": dict(Counter(e["status"] for e in completed)),
                              "seconds": time.monotonic() - started}), flush=True)
            if len(completed) == len(proposed["intended_ids"]):
                status = "cohort_completed"
                break
        else:
            status = "batch_limit_reached"
    except BaseException as exc:
        status = "error: " + repr(exc)
        raise
    finally:
        ledger_append({"event": "end", "invocation": invocation, "phase": args.phase,
                       "at_utc": now(), "seconds": time.monotonic() - started, "status": status})


if __name__ == "__main__":
    main()
