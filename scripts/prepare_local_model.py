"""Restore the previously used public Qwen checkpoint and verify every pinned file."""
from datetime import datetime, timezone
import hashlib
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import platform
import signal
import time

ROOT = Path(__file__).resolve().parents[1]
MODEL = "mlx-community/Qwen2.5-7B-Instruct-4bit"
REVISION = "c26a38f6a37d0a51b4e9a1eb3026530fa35d9fed"


def file_hash(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    started = time.monotonic()
    def deadline(*_): raise TimeoutError("Local checkpoint preparation exceeded 1800 seconds")
    signal.signal(signal.SIGALRM, deadline); signal.alarm(1800)
    runtime = ROOT / "runtime"
    os.environ.setdefault("HF_HOME", str(runtime / "hf-cache"))
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    expected = json.loads((runtime / "model_expected_files.json").read_text(encoding="utf-8"))
    target = runtime / "model"
    target.mkdir(exist_ok=True)
    missing = [name for name, sha in expected.items() if not (target / name).is_file() or file_hash(target / name) != sha]
    if missing:
        from huggingface_hub import snapshot_download
        print(json.dumps({"model": MODEL, "revision": REVISION, "files_to_restore": missing}), flush=True)
        snapshot_download(repo_id=MODEL, revision=REVISION, local_dir=target,
                          allow_patterns=missing, token=False, max_workers=4)
    actual = {name: file_hash(target / name) for name in expected}
    if actual != expected:
        raise ValueError("Downloaded files do not match the previously registered checkpoint")
    environment = {d.metadata["Name"]: d.version for d in distributions() if d.metadata["Name"]}
    result = {"model_id": MODEL, "model_revision": REVISION,
              "model_directory": "runtime/model", "files_sha256": actual,
              "model_file_sha256": file_hash(runtime / "model_expected_files.json"),
              "weight_bytes": (target / "model.safetensors").stat().st_size,
              "verified_at_utc": datetime.now(timezone.utc).isoformat(),
              "environment": environment, "python": platform.python_version(),
              "platform": platform.platform(), "preparation_seconds": time.monotonic() - started,
              "model_downloaded_this_run": bool(missing), "llm_generations": 0}
    (runtime / "model_identity.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (runtime / "requirements-lock.txt").write_text("\n".join(f"{k}=={v}" for k, v in sorted(environment.items(), key=lambda x: x[0].lower())) + "\n", encoding="utf-8")
    signal.alarm(0)
    print(json.dumps({"checkpoint_verified": True, "weight_bytes": result["weight_bytes"], "seconds": result["preparation_seconds"]}), flush=True)


if __name__ == "__main__": main()
