# Computing with Words: Knowledge, Questions, and Explanations

A study of language precision in **Computing with Words (CWW)**, followed by a ticket-advisor comparison with a local **Qwen2.5-7B-Instruct** model.

## Background

People describe travel with words such as “long distance” or “high concern about price.” These descriptions simplify information, but they can also merge useful differences. A practical advisor must decide which differences to retain, which questions to ask, and what to explain.

This project follows the CWW sequence of **language representation → reasoning with incomplete information → language output**. The theoretical study uses the real **Optima survey: 1,522 respondents**, including 758 Half Fare Travelcard holders and 170 GA Travelcard holders. The application uses separately constructed travel scenarios and a fixed official tariff snapshot.

The main frameworks are [Mendel's encoder–reasoning–decoder architecture](https://sipi.usc.edu/~mendel/publications/Mendel%20IJAMCS%202002.pdf), [Wu and Mendel's linguistic rule summaries](https://doi.org/10.1109/TFUZZ.2010.2088128), and [Wu's reconstruction-based decoding](https://doi.org/10.1016/j.ins.2013.08.050). Our implementation uses Type-1 fuzzy sets and a finite output vocabulary.

## Research questions

| Question | What we study | How we test it |
|---|---|---|
| **RQ1 — How much detail should language knowledge retain?** | How vocabulary granularity, shared activation, and rule count affect supported, reproducible summaries. | Compare five-level attitudes (**B**), three hard groups (**C**), and the same three groups with shared activation (**E**). Select rule counts within training data, then evaluate support, coverage, association direction, and redundancy on held-out respondents. |
| **RQ2 — When is an answer precise enough?** | When partial answers already determine a fixed model's judgment, and when further clarification is useful. | Keep all answers compatible with the visible information, enumerate up to 375 complete inputs, and compare five fixed/adaptive questioning strategies. |
| **RQ3 — What survives a short explanation?** | How degree-word detail and essential facts compete for limited space. | Express the same saved states using three output methods and 60/100/140/180-character budgets. Recover facts and fuzzy output shapes from visible text alone. |

The experiments form one computation: **RQ1's fixed vocabulary and rules feed RQ2; RQ2's saved states feed RQ3.**

## Main RQ findings

- **RQ1: coarser language improves support and coverage, with a cost.** For Half Fare summaries, class-balanced effective coverage rose from **0.8675 to 0.9326** when five attitude levels were grouped into three. Some original differences were merged, and repeated coverage increased. Additional shared activation did not consistently improve the main summary measures. Coverage is a weighted summary measure, not classification accuracy.
- **RQ2: coarse answers mainly reduce disclosed detail.** With three-group knowledge, adaptive coarse-to-fine questioning disclosed **1.478 fewer bits** than the fixed control, without a clear reduction in total questions. All terminal states matched their own full-information models. This measures preservation of a model's judgment, rather than correctness about a person's actual ticket ownership.
- **RQ3: richer degree words help when space is sufficient.** For representation C, reconstruction error fell from **0.1099 to 0.0800** with combined terms at 140 characters. At 100 characters, omitted content raised the combined-term error to **0.4346**. The order of facts and the available space matter together.

See the [theory results](theory/RESULTS.zh.md), [example rules with supporting data](theory/results/rq1/rule_cards.md), and [full research report](docs/REPORT.zh.md). Detailed reports are currently in Chinese; this README provides the English project overview and execution guide.

## Ticket-advisor application

We built a **CWW-inspired ticket advisor** that retains the user's possible travel conditions, checks them with a deterministic fare tool, asks when the remaining differences affect the choice, and produces a fact-based explanation.

The **LLM advisor** uses the pinned local Qwen2.5-7B-Instruct 4bit model through MLX. It independently chooses questions, calls the same fare tool, selects a returned purchase plan, and writes its explanation. Both systems receive the same public information, question menu, tariff material, and tool access.

Each response has a **120-word summary** and a **shared purchase-details panel** showing the plan actually selected. Plan correctness, summary fidelity, and panel consistency are evaluated separately.

RQ1 contributes explicit meanings and evidence organization; historical ownership rules are shared background. RQ2 contributes the handling of remaining possibilities and stopping decisions. RQ3 contributes checks on visible conditions, costs, limitations, and sources. Purchase costs come from the tariff tool.

The study contains **72 constructed scenarios: 24 development and 48 test**. Each has one structured input and three registered text forms, giving **288 consultations per system**. The test set contains 40 ordinary scenarios and eight separately reported boundaries. Tariffs are fixed to the **2026-06-01** snapshot; ordinary scenarios cover specified Frimobil zones, adult eligibility, and travel dates.

## Selected comparison results

A **robustly correct recommendation** is the same concrete purchase plan that is eligible, covers the journey, and has minimum cost for **every travel interpretation still allowed by the user's answers**.

| Ordinary structured test scenarios | CWW | Qwen |
|---|---:|---:|
| Complete information | 10/10 | 10/10 |
| Coarse information, one common optimal plan exists | 10/10 | 4/10 |
| Coarse information, the plan changes with the answer | 10/10 | 0/10 |
| Missing or subsequently corrected information | 10/10 | 5/10 |
| **Total** | **40/40** | **19/40** |

- Across the three registered text forms, ordinary-scenario robust correctness averaged **100% for CWW and 60.83% for Qwen**, averaging within each base scenario first.
- All applicable final-summary checks were satisfied in **45/48 CWW** and **0/48 Qwen** structured test consultations. Qwen's zero complete-summary count includes correct individual facts; source versions were omitted whenever applicable. CWW omitted the specific stopping reason in three boundary cases.
- Qwen used updated quotes in all **15 corrected-text consultations** and sometimes recovered from interface errors. Selecting an updated plan and accurately describing it were separate outcomes.

These are exploratory results for two fixed implementations and previously inspected scenario templates. The current inputs explicitly list allowed alternatives. The study does not measure general natural-language understanding or human comprehension.

More results: [application analysis](RESULTS.zh.md), [summary tables](results/application/AP2/paired/tables.md), and [per-base metrics](results/application/AP2/paired/base_metrics.csv).

## Run the modules

The original runs used **Python 3.13**. Theory and local-LLM dependencies are kept in separate environments. The MLX backend requires a supported **Apple silicon Mac**. Viewing saved results requires no model.

### 1. Clone the project

```bash
git clone https://github.com/inori0cc/cww-research.git
cd cww-research
```

### 2. Run RQ1, RQ2, and RQ3

Create a separate workspace with the fixed data and code. The helper does not run experiments or overwrite existing directories.

```bash
# From the repository root:
python3 scripts/create_reproduction.py theory ../cww-theory-run
cd ../cww-theory-run
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

# RQ1: select rule counts and evaluate linguistic summaries.
.venv/bin/python -m connected.budget --root . --protocol PROTOCOL.md --max-seconds 900

# RQ2: replay fixed and adaptive clarification strategies.
.venv/bin/python -m connected.replay --root .

# RQ3: generate budgeted text and recover its information.
.venv/bin/python -m connected.decode \
  --input results/rq2/primary_snapshots.jsonl.gz \
  --out results/rq3 --max-seconds 900

# Supporting descriptive analysis, rule cards, and figures.
.venv/bin/python -m connected.diagnostics --root .
.venv/bin/python -m connected.presentation --root .
```

Run the RQ modules in order. Each consumes the preceding module's saved outputs. The [theory protocol](theory/PROTOCOL.md) defines the comparisons and stopping rules.

### 3. Run the CWW application

```bash
# From the repository root:
python3 scripts/create_reproduction.py application ../cww-application-run
cd ../cww-application-run
python3.13 -m venv .venv
.venv/bin/python -m pip install numpy==2.5.5 pytest==9.2.0

.venv/bin/python -m application.ap2_cww \
  --prepared data/application/ap2_v2 \
  --out results/application/AP2/reproduce_cww --max-seconds 900

.venv/bin/python -m application.ap2_score \
  results/application/AP2/reproduce_cww --prepared data/application/ap2_v2
```

This replays the registered study scenarios. `application.cli --interactive --show-plan` is an older AP1 interactive demonstration; the evaluated AP2 system uses the commands above.

### 4. Run the local LLM comparison

In the new application workspace:

```bash
python3.13 -m venv .venv-mlx
.venv-mlx/bin/python -m pip install -r runtime/requirements-lock.txt

# Once at the start of this new reproduction:
# verifies an existing checkpoint, or downloads missing pinned files.
.venv-mlx/bin/python scripts/prepare_local_model.py

.venv-mlx/bin/python scripts/run_local.py \
  --phase pilot --run-label reproduce_pilot --prepare-only
.venv-mlx/bin/python scripts/run_local.py \
  --phase pilot --run-label reproduce_pilot --chunks 2
.venv-mlx/bin/python scripts/run_local.py \
  --phase main --run-label reproduce_main --prepare-only
.venv-mlx/bin/python scripts/run_local.py \
  --phase main --run-label reproduce_main --chunks 24

.venv-mlx/bin/python -m application.ap2_score \
  results/application/AP2/qwen_ap2_reproduce_main --prepared data/application/ap2_v2
```

To reuse local weights without copying them, add `--model-path /absolute/path/to/checkpoint` when creating the application workspace. The checkpoint is pinned to revision `c26a38f6a37d0a51b4e9a1eb3026530fa35d9fed` and verified by file hashes. No model weights are stored in this repository or the release archive.

The workspace starts a new finite campaign ledger. Continue an interrupted campaign with the same label and identity; do not rerun checkpoint preparation or reset its ledger between batches. `--chunks` limits batches and does not guarantee completion. See the [reproduction notes](docs/GITHUB_REPRODUCTION.md).

### 5. Inspect or reanalyze the published observations

The Git checkout contains source code, fixed inputs, and summary results. The [full study archive](https://github.com/inori0cc/cww-research/releases/tag/study-2026-12-11) also contains trained theory models, raw model replies, consultation traces, visible outputs, and semantic review records.

```bash
gh release download study-2026-12-11 --repo inori0cc/cww-research \
  --pattern CWW_Final_Project.zip --dir ../cww-artifacts
python3 -m zipfile -e ../cww-artifacts/CWW_Final_Project.zip ../cww-artifacts
cd ../cww-artifacts/cww_final
python3.13 -m venv .venv-analysis
.venv-analysis/bin/python -m pip install numpy==2.5.5

# Recompute tables from the original saved observations; no model call.
.venv-analysis/bin/python scripts/paired_analysis.py \
  --cww results/application/AP2/cww_main/scored.json \
  --llm results/application/AP2/qwen_ap2_main/scored.json \
  --inputs data/application/ap2_v2/public_inputs.jsonl \
  --semantic-review review/semantic_audit_records.jsonl \
  --out results/application/AP2/reanalysis --report REANALYSIS.md
```

New model runs require a new review of their actual visible text before reporting explanation fidelity. The original review records belong to the published observations.

## Project layout

| Directory | Contents |
|---|---|
| `theory/connected/` | RQ1 rule budgets, RQ2 clarification, RQ3 decoding, diagnostics and figures |
| `theory/empirical/` | Data preparation, vocabularies, rule learning and fuzzy inference |
| `application/` | Ticket conditions, CWW advisor, LLM interface, fare tools and evaluation |
| `data/application/` | Tariff materials, fixed scenarios, public inputs and replay answers |
| `scripts/` | Workspace creation, pinned model preparation, bounded local execution and analysis |
| `results/` and `theory/results/` | Selected saved results; complete observations are in the release archive |
| `docs/` | Study protocols, reproduction instructions and the full report |
| `artifacts/` | Full-archive inventory, verification record and download information |

The original Optima data and tariff documents retain their source attribution. Data provenance is recorded in [`theory/data/provenance.json`](theory/data/provenance.json); tariff sources are listed in [`docs/reference/TARIFF_SOURCES.md`](docs/reference/TARIFF_SOURCES.md).
