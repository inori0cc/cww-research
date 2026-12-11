# Reproduction notes for this repository

## Code and observations

The Git repository keeps the study source, fixed input data, reports and selected result tables. Large raw observations and trained theory models are in the `study-2026-12-11` release asset `CWW_Final_Project.zip`.

Archive SHA-256:

```text
9e4c05e9746e3f3c6ab82809ed1e19212e0c97844130952020a59fc45587942b
```

`artifacts/formal_release_manifest.json` describes that complete archive, rather than the smaller Git checkout. Detailed reports may link to trace or model files that become available after extracting the archive. The English root README links to summaries available directly in Git.

The archive preserves the original completed study. Its root README is the original Chinese release README. This repository adds the English overview and `scripts/create_reproduction.py`; the registered experiment source is unchanged.

## Fresh workspaces

From the repository root:

```bash
python3 scripts/create_reproduction.py theory ../cww-theory-run
python3 scripts/create_reproduction.py application ../cww-application-run
```

Use different destination names if these already exist. Creation refuses to replace an existing workspace. Theory preparation copies code, original person data, splits and protocols. Application preparation copies fixed inputs and the historical rule-card source, retains the compute allowance, and starts an empty execution ledger. It copies neither original run permits nor original model observations.

To reuse an existing local checkpoint when preparing the application workspace:

```bash
python3 scripts/create_reproduction.py application ../cww-application-run \
  --model-path /absolute/path/to/verified/Qwen2.5-7B-Instruct-4bit
```

This creates a symlink and copies no weights. The actual model files must match `runtime/model_expected_files.json`. If the checkpoint is unavailable, `scripts/prepare_local_model.py` restores the pinned public revision. Run model preparation once before creating permits for a new reproduction: it updates that workspace's model identity and environment record. Keep those records fixed when resuming.

The application workspace retains the original total local compute allowance of 21,600 seconds. Development runs, successful calls and failures all consume this allowance. A new run label does not reset the ledger. If a command reaches its batch limit, inspect saved progress and resume with the same label while the allocation remains available.

## Environments and checks

Use Python 3.13. The theoretical study uses `theory/requirements.txt` in a separate environment. The original local model environment is recorded in `runtime/requirements-lock.txt` and requires Apple silicon/MLX. CWW replay and saved-score analysis do not load a language model.

Optional engineering checks, within the relevant workspace and environment:

```bash
# Theory workspace, after its required outputs have been produced:
.venv/bin/python -m pytest -q tests

# Application workspace:
.venv/bin/python -m pytest -q tests
```

Tests using simulated transport check the interface and scoring code; the published LLM results come from actual saved local model calls.

## Analysis and semantic review

The README's analysis command reproduces tables from the complete published archive and writes to a new output directory. It does not call an advisor or run inference.

For newly collected runs, use their own `scored.json` files and review each actual displayed stage against the public information available at that turn. Record the six explanation criteria in the documented semantic-review format. Do not attach the original semantic labels to new responses. The frozen analysis script accepts the new review with `--semantic-review`.

The study's principal documents are [the theoretical protocol](../theory/PROTOCOL.md), [application protocol](APPLICATION_PROTOCOL.md), and [shared output requirements](AP2_OUTPUT_REQUIREMENTS.md).
