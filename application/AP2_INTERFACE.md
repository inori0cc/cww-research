# AP2 application interfaces

The current comparison contains 72 semantic consultations and 216 registered textual forms. Forty natural-language paraphrases are retained as deferred material and are not part of the input hash, intended inventory or current experiment. The original AP1 protocol, 72 cases, answer scripts and prompt files remain unchanged references.

`application.ap2.prepare(outdir=DATA/"ap2_v2")` prepares common prompts and six background cards. `load_inputs(outdir)` returns the 288 records. Preparation reads only the public cases to construct messages; the sealed-case path and checksum are evaluator metadata. The model receives the full registered tariff catalogue, source metadata, available calendar dates, minute-level timing definitions, eligibility definitions, finite word codebook and either the semantic state or registered text. Textual replies expose only requested answers and explicit corrections; a newly revealed calendar also brings its public dates. Quoted assumptions never become confirmed facts.

The background cards are C, outer fold 0, training ranks 1–3 for each target. Selection and card content exclude held-out quality statistics. The cards are nonpersonalized historical holder associations, marked `training_fit_only`; they do not change fare candidates, prices or questions. AP2's independent migration record is `data/application/ap2_v2/transfer_manifest.json`.

The local runtime entry point is:

```python
from application.llm_ap2 import collect

collect(
    permit_path,
    split=None, mode=None, limit=None,
    token_counter=backend.token_counter,
    transport=backend.transport,
    prepared_dir="data/application/ap2_v2",
    outdir="results/application/AP2/<method_id>",
    max_seconds=900,
)
```

The root owns model loading and supplies `token_counter(messages) -> int` and `transport(permit, messages) -> dict | str`. The counter must count the actual rendered chat template's tokens, not the length of a tokenizer result dictionary. Transport returns one complete OpenAI-style response, including any available token IDs, usage and backend measurements. The collector preserves that response before interpretation. It accepts one JSON object or a sole `json` code fence; the latter is recorded as a strict-format violation. Duplicate JSON keys, multiple actions, absent required fields and extra action fields are not repaired.

The permit records user authorization by source/reference and records checkpoint identity as verified by the agent. It does not claim that the user personally reviewed checksums. Required identities are `model_id`, `model_revision`, `model_file_sha256`, `tokenizer_sha256`, `chat_template_sha256`, `backend`, `method_id`, `inputs_sha256`, `runtime_files_sha256`, `runtime_dependencies` and `intended_ids`. Runtime file identities include the backend, actual entry script and dependency lock/fingerprint; installed dependency versions are checked, including Python. The run manifest additionally freezes every application Python file, all intended IDs and all prepared prompt hashes.

Runtime budgets are explicit: `max_new_tokens`, `context_window_tokens`, `max_generations`, `generation_timeout_seconds`, `case_timeout_seconds`, `temperature` and `seed`. The current root configuration uses 512 output tokens, 32,768 context tokens, 48 generations, 180 seconds per generation and 900 active seconds per case. Public task budgets are 6 requested fields, 32 quote attempts and 120 visible English words per response. The batch limit is separate from the case limit. A batch pauses before dispatch if it cannot leave the full generation deadline available; its remaining intended cases stay in the manifest. The effective generation deadline can be shorter only to enforce the remaining registered case budget, and is logged.

No history or quote information is dynamically removed. JSON whitespace is compacted, but every returned regime, plan ID, total, product, date, activation and source remains available. An over-context prompt stops with a recorded failure. A backend `finish_reason="timeout"` or `local_execution.timed_out=true` preserves the partial raw response without accepting it as advice. Transport must enforce its deadline; elapsed violations are also recorded by the collector.

Requests are logged durably before dispatch, and raw responses before interpretation. Recovery uses saved responses and transitions. A dispatched request with no durable response becomes an unknown-outcome failure, not a reason to regenerate. Completed failures are not automatically retried. Split/mode/limit arguments filter only the current invocation; they never reduce the intended denominator. A run with different model, prompt, code or runtime identity requires a separate directory and retained original observations. A corrupt journal remains unchanged; collection stops, while scoring retains the full intended inventory and reports that only the intact prefix was readable.

Quote actions are tool steps. The registered correction schedule counts ask/answer/conditional/stop decisions, matching the CWW advisor's decision boundary. All displayed ask fields consume the question budget even when a correction interrupts them. An answer triggering a correction is logged as provisional; final scoring uses the last user state. Every stage retains exact visible summary text and word counts. AP2-adapter-2 also writes the same common purchase-details output for each system, from only its selected prior quote ID. See AP2_DEVELOPMENT_AMENDMENTS.md for the versioned changes and test-exposure disclosure.

Matched CWW and scoring commands are:

```sh
python -m application.ap2_cww --prepared data/application/ap2_v2 --out results/application/AP2/cww_main --max-seconds 900
python -m application.ap2_score results/application/AP2/cww_main --prepared data/application/ap2_v2
python -m pytest -q tests/test_application_ap2.py tests/test_application_presentation_v2.py tests/test_application_independent.py
```

`application.ap2_cww.run_cww(...)` uses the same 288 inventory, six cards, public definitions, quote tool and budgets. Its public quote results are logged before the decision that used them. Its plan/rule logic is the CWW-inspired hybrid already registered for the application; it is not the unchanged Optima RQ2 question policy. The preserved v1 matched CWW run completed all 288 consultations under source identity `a491fda8f7966933f6cc2a1374609bf6d97660e2cdb36b9cde774c3eb281d0a5`.

`application.ap2_score.score_run(run_dir, prepared_dir=..., write=True)` returns `rows`, `summary` and `semantic_audit`; it writes `scored.json`, `consultation_metrics.csv` and `semantic_audit_queue.jsonl`. The saved JSON contains run/method/input identity, all intended rows and summary. It checks identity, inventory metadata and prepared records against one another. Not-started, interrupted and malformed consultations stay in the denominator. Missing final plans have null eligibility/cost/excess rather than invented failure prices; unknown-dispatch latency is null, while observed transport-error durations are included.

Money and eligibility are scored with the independent forward-DP reference and plan audit, not the advisor's selected regime. Robust correctness requires one concrete plan to cover every compatible reading at its minimum cost; a singleton regime alone is not a stability certificate. Question diagnostics count repeats, already-singleton known fields, missing placeholders, unavailable answers and questions asked after an independently checkable public robust-plan certificate. Repetition after a correction is not automatically unnecessary, and these diagnostics do not establish a globally minimal number of questions.

The semantic audit queue includes every visible ask/quote/answer/conditional/stop, the public state at that turn and only earlier public quote evidence. Provisional advice is retained separately. Both systems use the same fact checklist and evidence-span judgments; all judgments initially remain unverified. The AP1 lexical extractor is excluded from primary AP2 explanation scores. A stop/conditional action whose text asserts certainty still requires semantic review. Later corrections and hidden reference itineraries are not evidence against what was supported at an earlier turn.

Report ordinary 40, new boundary 4 and repeated boundary 4 separately for test semantic. For registered text, average the three forms within base case before paired analysis. The four repeated boundaries are regression checks, not new independent boundary cases. The 40 ordinary cases share 20 template families. Main interpretation follows compatible information, necessary clarification and final condition/evidence/uncertainty preservation; task fees and qualification are separate correctness measures.

Validation: 41 focused AP2/independent checks passed, and the complete project suite passed 144 tests in 74.37 seconds with `PYTHONPATH=theory`. Bare pytest initially could not import the copied theory subproject's `connected` and `empirical` packages; the explicit theory path resolves those collection errors without modifying the read-only theory files. No application source is changed during the root's live model pilot.

AP2 v2 presentation uses `build_shared_details(plan_id, quote_calls, visible_state, catalogue)` and `write_visible_advice(run_dir, record_id, turn, summary_text, shared_details)`. The pure detail builder has no fare solver, hidden answer, file-read or plan-selection dependency. It returns `status`, `selected_plan_id`, `data`, `markdown` and `sha256`; `data` preserves the source plan, quantity/unit/line/total amounts, validity and activation dates, source metadata, and every matching quote's public assumptions. Each assumption is confirmed, compatible but unconfirmed, or incompatible with the current public state. A missing selection or unknown ID displays no guessed products. Conflicting objects with one ID are rejected.

Actual Markdown and JSON views are saved under `visible_advice/<record-hash>/turn_NNN.*`. They keep `summary_text` and `shared_details` separate, including provisional turns before an explicit correction. The scorer verifies file hashes and content against collected events. The common audit queue includes the actual detail payload both at top level and in the `shared_details` fact-checklist entry, so the existing four-key public-evidence hash covers the display. Shared-detail completeness/consistency remain null pending independent audit; the mechanical amount-sum flag does not stand in for that audit. Neither the shared panel nor a reference to it is credited as direct date recovery in the summary.
