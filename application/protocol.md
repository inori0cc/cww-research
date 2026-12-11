# Frozen application protocol AP-1

Registered before generation of application test observations, 2026-12-10.
This implements Research Plan v1.1 §15. No LLM call or model download is authorised.

## Scope and objective

Compare the minimum purchase outlay for one adult aged 30, resident in Switzerland,
second class, first purchase, travelling alone on the same explicitly confirmed
Frimobil zone set (10 or 10+11). Dates lie in 2026-06-01–2026-12-12. No distances
are converted to zones. No employer, school, family-GA, military, disability,
new-resident voucher, bicycle, dog or accompanying-child entitlement is present.
No cancellation, refund, parking or bicycle hire is requested. This is a frozen
ordinary-tariff comparison, excluding limited-inventory/seasonal promotions, not
a live-price service. Net refund optimisation is a different task.

The source package uses T651.4, T654, T658 and T601, all edition 2026-06-01.
Registered products: ordinary/reduced singles and day cards; adult weekly,
calendar-month, annual and FlexiAbo 100-day cards; first-purchase Half Fare;
adult annual GA, GA monthly contract (minimum six months), standalone GA month;
national Half Fare day and six-day cards; Half Fare PLUS 1000/2000/3000; regional
PubliBike add-ons. Restricted products and promotions are explicitly catalogued
as out of scope. National products, duplicate Flexi cards, split-zone subscriptions
and payment products are removed only with tariff-based dominance certificates.

The solver enumerates Half Fare on/off × Flexi on/off and annual/GA alternatives.
Within each regime it optimises all combinations of singles, day, week and month
tickets with integer-cent dynamic programming. Flexi activations are selected
jointly with those purchases. Two Flexi cards cost more than one annual pass.
All exact-cent ties in regime totals are accepted. Within each regime, one
deterministic minimum-cost purchase schedule is displayed; candidate precision
and recall refer to these named regimes, not to the exponentially many equivalent
purchase-date schedules. Every final concrete purchase schedule is independently
checked for coverage and cost. The independent evaluator uses a forward dynamic
programme and its own session/expiry calculations, never the advisor selector.

## Visible information, CWW and tools

The application has a separate semantic state: confirmed zone set, a finite list
of explicit calendar alternatives, daily timing alternatives and eligibility.
Its type-1 word codebook records membership values; the compatible set is its
0.5-cut. These are designed words, not measured public meanings. Exact input is
a singleton. RQ2 contributes compatible interpretations and selective questions;
RQ3 contributes visible conditions and source-specific explanations. Survey
rules can be loaded only as historical background. They never prune a fare
candidate, change its price or supply the hidden itinerary.

The shared quote tool receives only declared public inputs or marked hypothetical
completions. It returns prices and concrete minimum-cost schedules for every
regime, without selecting a question or accessing a case store. One complete
declared itinerary costs one quote operation; batch size is logged. Maximum 32
quote/eligibility operations per consultation, including cache requests; internal
DP transitions are separately counted. No full-input reference oracle is exposed.

All compatible interpretations are enumerated when there are at most 16.
Above this bound, return computation_unfinished (not a stability proof).
A concrete plan is robust only if it is feasible and minimum-cost for *every*
compatible interpretation; plan feasibility is explicitly checked, including
ticket expiry and zone coverage. Different minimum costs prove no single fixed
purchase plan is optimal throughout. Otherwise absence of a common canonical
plan is conservatively unresolved unless a compatible witness proves a change.
The objective is a fixed concrete purchase plan; a conditional comparison is
allowed when quantities or purchase dates remain unknown.

Questions resolve one field. Eligibility/zone confirmation comes first when
needed, then minimise worst-answer-branch candidate-regime count, then worst
branch cost range, then fixed order zones, calendar, timing, eligibility.
An unavailable answer is recorded and not repeatedly requested. Six requests
maximum; checkpoints 0,1,2,4,6. Initial state correction, if registered, arrives
as an explicit user event before the next decision and replaces the old field.
It is not a hidden label. All answer values remain in the evaluator/replayer.

## Frozen cases and comparison

72 new base scenarios: 24 development (20 ordinary,4 boundary), 48 test
(40 ordinary,8 boundary). The 40 ordinary test cases comprise ten each of
complete, coarse-stable, coarse-variable, missing/corrected. Template family IDs
are retained. Three English textual forms have exactly the same information.
Primary comparison uses the semantic state; text supplements use a finite
registered grammar, not claimed general natural-language understanding.

The generator, catalogue, calendars, answer scripts, full reference answers,
public forms and protocol are SHA-256 frozen before test observations. Reference
answers are computed independently. Output collection verifies hashes first;
frozen inputs cannot be silently regenerated. No protocol change is made from
test outcomes. Corrections to code require retained original results and a
documented rerun, not replacement of the input freeze.

Both systems receive the same catalogue, public codebook, calendars, instructions,
question menu, quote tool and source cards. No answer key or hidden fields are
included. LLM defaults: greedy, 512 new tokens, independent context per case,
JSON actions ask/quote/answer/conditional/stop; raw text, parsed action, failures,
runtime, prompt/model hashes and tool provenance retained. Approval must be
recorded in a local permit file before the adapter can contact a local endpoint.
Maximum 120 whitespace-separated visible English words per response, including
product names, costs and citations. Overlength is scored without repairing text.

## Reporting and diagnostics

Report coverage, eligibility, exact-cent cost correctness and excess cost;
premature certainty; candidate precision/recall; question/repeat/unrelated counts;
budget stops; visible source/condition/product/cost audit; paraphrase agreement;
quote operations, DP states and runtime. Boundary cases have separate denominators.
No overall weighted score. Families and base scenarios, not 216 paraphrases, are
independent units. LLM results remain explicitly not_run until approved collection.

Auxiliary diagnostics: remove historical rules (should leave fees unchanged),
remove selective clarification (ask fixed fields), remove compatible-set checks
(choose the first reading), and remove visible provenance/conditions from the
decoder. These are component diagnoses, not additional principal systems.
The catalogue tool's contribution is reported separately from CWW representation,
questioning and decoding; zero rule-removal effects are retained.
