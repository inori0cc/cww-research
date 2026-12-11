# Reproducing the course project

Use Python 3.13 and separate environments for the theory and the MLX application. The root README gives the commands in execution order.

## Prepare a workspace

```bash
python3 scripts/create_reproduction.py theory ../cww-theory-run
python3 scripts/create_reproduction.py application ../cww-application-run
```

The helper copies the final code and fixed inputs into a new directory. It refuses to overwrite an existing directory. A theory run produces its own RQ1 models, RQ2 snapshots, and RQ3 outputs. An application run begins with an empty ledger and records a new execution identity.

To reuse a checkpoint already on disk:

```bash
python3 scripts/create_reproduction.py application ../cww-application-run \
  --model-path /absolute/path/to/Qwen2.5-7B-Instruct-4bit
```

This links the checkpoint without copying it. Run `scripts/prepare_local_model.py` once in the new application's MLX environment before creating run permits. The script verifies the pinned file hashes and downloads only missing or mismatched files. Model weights are not included in Git.

## Fixed inputs and execution

The final application uses `data/application/ap2_v2`. Its 288 prompts, background cards, source scenarios, tariffs, and historical RQ1 rules preserve the completed study's input bytes. The preparation manifest checks only these final dependencies. Code hashes are recorded anew for each reproduction.

The configured total compute allowance is 21,600 seconds. `--chunks` limits batches; it does not guarantee completion. Resume an interrupted campaign using the same run label and identity while time remains. Keep its ledger and model identity fixed between batches.

`data/application/sealed_cases.json` supplies answers and scoring references to the evaluator. It is not supplied to either advisor. The text variants explicitly list possible interpretations, and are not a general natural-language benchmark.

## Tests and evaluation

Run `python -m pytest -q tests` in each reproduction workspace. Artifact-dependent theory checks skip until the corresponding experiment outputs are available. The synthetic collector checks do not invoke an LLM.

`application.ap2_score` scores each new consultation trace. `scripts/paired_analysis.py` compares the two scored runs, averaging registered text variants within a base scenario. Review new visible text using [SEMANTIC_REVIEW.md](SEMANTIC_REVIEW.md) before reporting explanation fidelity. Each review record is bound to the displayed text and public evidence; absent review records are left unevaluated.

The repository retains selected final CSV tables. Experiment reports, development runs, old prompt versions, and collection logs are kept outside the course-project repository.
