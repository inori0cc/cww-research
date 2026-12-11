# AP2 development amendments

This is a versioned usability and interface correction before the formal local-LLM comparison. It does not claim that all application test cases were untouched: the CWW test trajectories had already been inspected during debugging. In particular, the v1 evidence includes an unknown cost range rendered as zero in `test_boundary_08`, and missing explicit purchase schedules. Those observations and the user's subsequent request for usable two-layer advice are retained and disclosed.

## Preserved v1

- Application Python files: `runtime/development_v1_snapshot/application/`, with a snapshot manifest. All 19 files matched the v1 CWW run's recorded source hashes before copying. The interface/implementation documents were also copied before updating them.
- Prepared inputs: `data/application/ap2/`, unchanged. Its input SHA256 is `39e5770fd3b693b4ad5f4bde4348971ae53b3a5da777a9f55da7258223a184eb`.
- CWW observations: `results/application/AP2/cww/`, unchanged.
- First real six-case development pilot: `results/application/AP2/qwen_ap2_pilot/`, unchanged. Root reports six completed consultations: four format failures and two quote-budget exhaustions, 764.3 seconds. These failures are not replaced or counted as successful observations.
- Root preserves v1 runtime scripts, permits and protocol separately. Independent v1 semantic-review records remain available.

## Authorized changes in AP2-adapter-2

1. The system instruction now uses five valid JSON syntax templates with placeholder strings. It explicitly requires one scalar public choice for each `declared` field and a list of returned regime ID strings for `candidates`; entire quote/regime/purchase objects are not candidates. Empty candidates remain legal. The parser, validator and action semantics have not changed, and missing values are never invented.
2. The instruction states that all monetary catalogue prices and quote amounts are CHF cents, including price fields without a `_cents` suffix, and that CHF equals cents divided by 100. The illustrative conversion is a unit example, not a case answer.
3. Both systems now have the same presentation module: at most 120 words of advice summary plus a separate purchase-details view. The shared view renders only the system's actual selected ID from its prior returned quotes. No selection means no plan display; an unknown ID stays missing. It cannot choose a cheaper plan, repair an erroneous selection, or consult hidden answers.
4. The common view preserves product quantities, purchase dates, time-validity windows, activation dates, original unit and total amounts, and tariff sources. It reports the quantity × unit sum without correcting the original total. Each quote assumption is classified against the public state of that turn as confirmed, compatible but unconfirmed, or incompatible. All matching quote origins are retained. Provisional and final views are bound to their own state and prior quotes.
5. The AP2 CWW summary decoder states critical pass validity intervals directly, including each monthly pass's start and end. Daily single-ticket detail may be referenced in the actual shared panel. Existing unresolved reasons are rendered in ordinary language. This changes presentation only: the CWW decision, question, candidate, fare and stopping algorithms are unchanged. AP1's old renderer remains intact for historical reproduction.
6. A full compatible-reading cost range is displayed only when the existing assessment reports complete enumeration, nonempty quoted rows and no invalid branch. Otherwise the summary says the full range cannot yet be determined. A partial supported subset is not represented as the full range; a genuinely established zero remains zero.
7. Actual Markdown and JSON views are saved per consultation and turn. Events, including provisional advice, retain the exact summary and detail payload plus file hashes. The scorer verifies these artifacts and includes the common display in the shared fact checklist, so the existing public-evidence hash covers it. Summary and shared-detail judgments remain separate; detail completeness/consistency are unverified until independently audited.

## Unchanged experimental choices

The formal inventory remains 72 semantic plus 216 registered-text consultations. The 40 natural paraphrases remain deferred and are excluded. No scenario, hidden answer, correction, tariff, codebook, training-card selection, decision rule, quote serialization, reference scorer or success threshold was changed. Test semantic remains 40 ordinary cases, four new boundaries and four repeated regression boundaries; the ordinary cases share 20 template families.

Question budget 6, quote-attempt budget 32, summary budget 120 words, 512 generated tokens, 32,768 context tokens, 48 generations, greedy decoding and the root's registered time limits remain unchanged. The local model is still owned and called by the root runtime. Repeated quote behavior was not given a targeted strategy fix. No backend fallback or outcome-conditioned retry was added.

The second development pilot is limited to the same six registered development consultations; both pilots together use 12 real development consultations. The v2 main inputs are `data/application/ap2_v2/` and the matched CWW run is `results/application/AP2/cww_main/`. Source identity is frozen before the second live pilot and maintained during formal collection. Root records the final runtime permit and method identities.

## Verification scope

Failure-first presentation tests cover missing/unknown selections, literal preservation of original purchase facts, current-state assumption classification, inconsistent totals, no hidden/solver access, monthly intervals, unknown versus real-zero ranges, and immutable separate display artifacts. Existing collector recovery, budget, prompt-information, manifest-denominator and independent-reference checks are retained. Independent review adds actual public boundary and wrong-selected-plan counterexamples. Only application checks are repeated for this amendment; the frozen theory experiment is not rerun.

These changes are implementation and interface corrections, not evidence that either system has better explanations or human understanding. Semantic comparisons use the same summary criteria and evidence-span review. The common detail module's correctness is reported separately from each system's language performance.
