# Application implementation and observed results

The application is a **CWW-inspired hybrid advisor**: finite word meanings and
compatible readings, selective clarification, state-preserving explanations,
and a deterministic official-tariff tool. Minimum purchase cost comes from the
tariff planner. The Optima Mamdani holder model is historical background only.
It is not mapped onto incompatible journey variables and does not select tickets.

The frozen scope and choices are in `application/protocol.md` (AP-1). Source
verification and catalogue restrictions are in `docs/TARIFF_SOURCES.md`.
`data/application/transfer_manifest.json` records each research-to-application
change. RQ2's application policy minimises worst-branch candidate count, then
cost range; it is not the survey experiment's expected-information-gain policy.

## Run and inspect

From the project root, using its Python environment:

```bash
python -m pytest tests/test_application_core.py tests/test_application_llm.py -q
python -m application.cli --answer calendar=dense_20_o2 --show-plan
python -m application.cli --interactive --show-plan
python -m application.post_audit
python -m application.reaudit
```

The demonstration starts with confirmed zones 10+11, one or twenty consecutive
travel dates starting 3 June, and a morning/evening return. It first asks for the
calendar. Answering `dense_20_o2` gives one two-zone monthly pass, **CHF 81**,
valid **3 June–2 July 2026**. It prints the public state, concrete schedule and four
official source links. The CLI never reads `sealed_cases.json`.

`python -m application.run` is the full non-LLM experiment command. It refuses
to overwrite saved raw observations. To reproduce in a fresh copy, retain the
input freeze and use an empty `results/application/` directory. Do not regenerate
the scenario fixture merely to rerun the experiment. `build_fixtures` itself
refuses to overwrite an existing freeze.

## What is frozen and what was run

There are **72 constructed base scenarios**: 24 development and 48 test. The test
set has 40 ordinary cases (ten in each of four input conditions) and 8 boundaries.
The boundary records `test_boundary_01`–`04` exactly repeat
`dev_boundary_01`–`04`: they are **regression retests**, not unseen evaluation
cases. Only the other four boundary inputs are new relative to development.
The 40 ordinary test inputs have no exact development duplicate, but use
20 template families also present in development. The frozen AP-1 description
of all records as “new” therefore overstates boundary novelty; this correction
supersedes that wording without changing the frozen cases or their results.
Each has three semantically equivalent registered English forms. Full answers,
initial states, scripts, calendars, independent cost references and official
sources were hashed before collection. `freeze.json` stores the hashes.

Executed: 360 semantic consultations (main plus four component diagnoses), 216
text consultations, and 58 correctness tests. The CPU run took 9.85 seconds on this
Apple arm64 machine. Raw observed outputs, queries and responses are retained in
`results/application/*observations.jsonl.gz`; all final decisions are also in
`decision_evidence.json`. No old-system benchmark observations were reused.

| Information-request budget | Ordinary test answers | Correct among answered | Premature certainty |
|---:|---:|---:|---:|
|0|25/40|25/25|0|
|1|33/40|33/33|0|
|2|35/40|35/35|0|
|4|40/40|40/40|0|
|6|40/40|40/40|0|

At budget 6, all 40 concrete plans were eligible, exact-cent correct and incurred
zero excess cost. The advisor used 27 field requests (0.675 per case); ten complete
and ten stable-coarse cases required none. Eight boundaries are separate:one
large compatible set became answerable after clarification; the other seven
remained outside scope or lacked an available necessary answer. No invalid plan
was issued. An unavailable answer is not silently filled.
These eight boundary observations comprise four development regression retests
and four new inputs; they must not be described as eight unseen cases.

The three text forms agree on final action/plan for 72/72 base scenarios. This is
evidence for the **registered grammar**, not general natural-language robustness.
Maximum observed tool use was 12/32 operations and the longest observed explanation
was 71/120 words. Text forms and repeated states do not increase the number of
independent scenarios. Family tables are in `family_metrics.json`; the 40 ordinary
test cases use 20 template families, also represented in development.

## Component evidence

| Diagnosis | Ordinary test observation | Interpretation |
|---|---|---|
|Remove historical rule cards|Same 40 plans and 27 requests|Holder rules were background; no purchase improvement can be attributed to them|
|Ask all uncertain fields in fixed order|Same 40 correct plans, 39 requests; 12 unnecessary|Selective clarification saved 12 requests on this constructed set|
|Choose only the first compatible reading|35/40 valid/correct plans; 15 premature conclusions|A lucky correct hidden-point answer can still lack support over the visible range|
|Remove source/condition text|Same plans; 0/40 explanations retain the registered provenance fields|Visible evidence depends on rendering, independently of cost selection|

The “first reading” diagnosis has five invalid plans; they receive no fabricated
finite excess-cost value. Across all 72 cases, removing historical rules changes
0 final actions/plans. These diagnoses are not extra principal comparison systems.
They do not show superiority over an LLM.

The ordinary test optimum is the mixed ordinary-ticket regime in all 40 cases,
split equally between one and two zones. It may contain singles, days, weeks or
months. Half Fare, Flexi and GA are still evaluated. Their lack of wins here is
not evidence that they are never worthwhile. A separate hand-checked unit case
of 75 spaced two-zone travel days verifies the CHF 374 Flexi optimum; it is not
added to the main-test denominator.

## Exactness, disclosure and limits

`fare.py` optimises concrete purchases using a backward DP. `reference.py`
independently computes forward shortest paths, rechecks session counts and
reprices/validates each recommendation. Both use the same frozen official prices;
the scorer never calls the advisor selector. Robust advice requires the same
concrete plan to cover and attain minimum cost in every compatible reading.
Large sets and inconclusive canonical-plan intersections stay unresolved.
Candidate metrics concern optimal named regimes; all tied purchase-date schedules
are not exhaustively listed. Final plans are always independently checked.

The independent review found an eligibility-audit defect: a Half Fare card's
presence was checked, but its dates were not. Three negative regressions reproduced
the error for an expired card, a future card and a card covering only the first
travel day. The corrected evaluator requires a valid Half Fare card for every
reduced ticket and every journey it covers; a legal two-day card/ticket plan
remains valid at CHF 194.60. Saved consultations were re-audited without rerunning
the advisor or changing inputs. The ordinary test result remains 40/40 eligible
and cost-correct. `results/application/corrections.json` records the before/after
metric and raw-log hashes; `scenario_overlap_audit.json` records the four repeated
boundary pairs. `python -m application.reaudit` reproduces this audit from logs.

Source labels distinguish user statements, design assumptions, tariff facts and
historical rules. The saved visible-text audit does not credit omitted information
from machine-only fields. It is a finite extractor, not a human-comprehension
experiment. For future LLM prose, unfamiliar phrasing needs evidence review;
failure to match a CWW-specific string is not proof of falsehood.

## LLM status and execution after user review

**No LLM has been run or downloaded.** 288 initial prompts are prepared: 72 semantic
and 216 textual inputs. No hidden itinerary, scripted future correction or answer
key enters those prompts. The adapter supports genuine multi-turn questions,
declared-input quotes, corrections, raw response logs, independent contexts and
resume at completed records. Greedy generation uses at most 512 new tokens.

```bash
python -m application.llm prepare
# After the user approves exact model, revision, file checksum and frozen inputs:
python -m application.llm collect --approval data/application/approved_llm.json --split dev
python -m application.llm collect --approval data/application/approved_llm.json --split test
python -m application.llm collect --approval data/application/approved_llm.json --split test --mode text
python -m application.score_llm results/application/llm_test_semantic_raw.jsonl
```

`llm_approval_template.json` has `approved:false`. Collection rejects it before
any network request. The endpoint must be explicitly approved localhost; this
code starts no model server. The user must review the model/server configuration
and context capacity before permitting collection. Prepared initial prompts are
up to 40,704 characters; a quote can add 22,687 characters. Long consultations can
exhaust a small context window, and such failures remain observations rather than
being silently retried with a favourable setting. The preparation record's 32,768
token context target is a server requirement, not a verified model execution.

Future cost/eligibility scoring uses the same independent reference. The scorer
keeps failed attempts in the coverage denominator and flags free-form explanation
claims for review rather than declaring unfamiliar wording false. There are
currently **zero paired new-CWW/LLM observations**, so the two-system APQ remains
unfinished until the approved collection and paired analysis are performed.
