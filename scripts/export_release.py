"""Export a completed research release without duplicating local model weights."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
OUTPUTS = ROOT.parents[1] / "outputs"


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify_analysis(evidence):
    """Require the completed, source-bound review before making a release."""
    registration = json.loads((ROOT / "runtime/formal_study_registration.json").read_text())
    fixed = {**registration["application_code_sha256"], **registration["protocol_sha256"],
             "scripts/paired_analysis.py": registration["analysis_script_sha256"],
             "runtime/permit_main.json": registration["permit_main_sha256"],
             "data/application/ap2_v2/public_inputs.jsonl": registration["input_sha256"]}
    for relative, expected in fixed.items():
        if sha(ROOT / relative) != expected:
            raise RuntimeError("Registered source changed: " + relative)
    ledger = [json.loads(line) for line in (ROOT / "runtime/execution_ledger.jsonl").read_text().splitlines() if line.strip()]
    starts = {r["invocation"] for r in ledger if r["event"] == "start"}
    ends = {r["invocation"] for r in ledger if r["event"] == "end"}
    if starts != ends or not any(r.get("phase") == "main" and r.get("status") == "cohort_completed" for r in ledger):
        raise RuntimeError("The formal collection has no closed, completed execution ledger")
    path = ROOT / "results/application/AP2/paired/analysis.json"
    analysis = json.loads(path.read_text())
    review = analysis["semantic_review"]
    if review.get("review_complete") is not True or not review.get("expected_stages") or review["reviewed_stages"] != review["expected_stages"]:
        raise RuntimeError("All intended test consultations require completed visible-output review")
    sources = {}
    for raw, expected in analysis["source_sha256"].items():
        source = Path(raw)
        source = source if source.is_absolute() else ROOT / source
        if sha(source) != expected:
            raise RuntimeError("Analysis source changed after aggregation: " + raw)
        sources[source.resolve()] = expected
    required = [ROOT / "review/semantic_audit_records.jsonl", ROOT / "scripts/paired_analysis.py",
                ROOT / "data/application/ap2_v2/public_inputs.jsonl"]
    for system, name in (("cww", "cww_main"), ("llm", "qwen_ap2_main")):
        source = ROOT / "results/application/AP2" / name / "scored.json"
        required.append(source)
        if analysis["frozen_runs"][system]["run_id"] != evidence[name]["run_id"]:
            raise RuntimeError("Analysis does not refer to the formal run: " + name)
        if sources.get(source.resolve()) != evidence[name]["scored_sha256"]:
            raise RuntimeError("Analysis does not bind the final score: " + name)
        progress = [r for r in analysis["progress"] if r["system"] == system]
        if sum(r["intended_records"] for r in progress) != 288 or any(r["completed"] != r["intended_records"] for r in progress):
            raise RuntimeError("Analysis still contains uncompleted consultations: " + system)
    if any(p.resolve() not in sources for p in required):
        raise RuntimeError("Required analysis provenance is missing")
    return {"analysis_sha256": sha(path), "reviewed_test_stages": review["reviewed_stages"],
            "semantic_review_sha256": sources[(ROOT / "review/semantic_audit_records.jsonl").resolve()],
            "registered_sources_unchanged": True, "execution_ledger_closed": True}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--destination", type=Path, default=OUTPUTS / "cww_final")
    args = parser.parse_args()
    destination = args.destination.resolve()
    if not destination.is_relative_to(OUTPUTS.resolve()) or destination.exists():
        raise ValueError("Use a new release directory inside this workspace's outputs")
    evidence = {}
    for name in ("cww_main", "qwen_ap2_main"):
        scored_path = ROOT / "results/application/AP2" / name / "scored.json"
        scored = json.loads(scored_path.read_text(encoding="utf-8"))
        rows = scored["rows"]
        if len(rows) != 288 or any(not row["completed"] for row in rows):
            raise RuntimeError("The formal cohort is incomplete: " + name)
        evidence[name] = {"run_id": scored["run_id"], "intended": len(rows),
                          "scored_sha256": sha(scored_path)}
    if not (ROOT / "RESULTS.zh.md").is_file():
        raise RuntimeError("The paired interpretation must be written before exporting")
    analysis_verification = verify_analysis(evidence)

    def ignore(directory, names):
        directory = Path(directory)
        omitted = {n for n in names if n in {"__pycache__", ".pytest_cache", ".ruff_cache", ".DS_Store"}}
        if directory == ROOT / "runtime":
            omitted |= {n for n in names if n in {"model", "hf-cache"}}
        return omitted

    shutil.copytree(ROOT, destination, ignore=ignore)
    model_link = destination / "runtime/model"
    model_link.symlink_to(os.path.relpath(ROOT / "runtime/model", model_link.parent), target_is_directory=True)
    files = {}
    for path in sorted(destination.rglob("*")):
        if path.is_file() and not path.is_symlink():
            files[str(path.relative_to(destination))] = sha(path)
    manifest = {
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "formal_runs": evidence, "files_sha256": files,
        "analysis_verification": analysis_verification,
        "model_weights": {"local_reuse": "runtime/model is a relative symlink to the already verified project checkpoint",
                          "duplicated_weight_bytes": 0,
                          "portable_restore": "Use scripts/prepare_local_model.py with runtime/model_expected_files.json on another computer"},
        "note": "Raw development runs and prior-version code snapshots are retained separately from the formal comparison.",
    }
    (destination / "RELEASE_MANIFEST.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"release": str(destination), "files": len(files), "formal_intended_each": 288,
                      "model_weights_duplicated": False}), flush=True)


if __name__ == "__main__":
    main()
