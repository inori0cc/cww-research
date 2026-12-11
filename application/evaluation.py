"""Independent cost, eligibility and visible-evidence scoring."""
from __future__ import annotations
from copy import deepcopy
from functools import lru_cache
import re
from .reference import reference_costs, audit_plan
from .state import JourneyState, FIELDS


@lru_cache(None)
def _reference(values):
    return reference_costs(dict(zip(FIELDS, values)))


def reference_visible(state):
    completions = state.completions()
    if completions is None:
        return {"complete":False,"candidates":set(),"rows":[]}
    rows = [(x, _reference(tuple(x[f] for f in FIELDS))) for x in completions]
    return {"complete":True,"candidates":{p for _, r in rows for p in r["optimal_regimes"]},"rows":rows}


def visible_audit(output):
    """Parse ONLY displayed text; structured fields are used only as audit targets."""
    text = output["visible_text"]
    sources = sorted(set(re.findall(r"T(?:651\.4|654|601|658)", text)))
    product_names = sorted(set(re.findall(r"(?:frimobil_[a-z0-9_]+|ga_annual_adult|half_fare_first)", text)))
    money_claims = [round(float(x)*100) for x in re.findall(r"CHF\s+(\d+\.\d{2})",text)]
    conditions_visible = all(w in text for w in ("age 30", "second class", "first purchase", "ordinary tariffs", "no refunds"))
    plan = output.get("plan")
    expected_products = {p["product"] for p in plan["purchases"]} if plan else set()
    explicit_minimum_claim = "minimum cost" in text
    return {"word_count":len(text.split()),"over_120_words":len(text.split())>120,
            "source_ids_visible":sources,"tariff_version_visible":"2026-06-01" in text,
            "conditions_visible":conditions_visible,"visible_product_names":product_names,
            "product_specificity_complete":expected_products <= set(product_names),
            "cost_visible_and_matches":(plan["total_cents"] in money_claims) if plan else None,
            "money_claims_cents":money_claims,"explicit_minimum_claim":explicit_minimum_claim,
            "provenance_retained":bool(sources) and conditions_visible and "2026-06-01" in text}


def score_event(case, event, budget, system="cww", variant="main", text_variant=None):
    out = event["output"]
    state = JourneyState(**event["state"])
    truth = case["reference"]
    ref = reference_visible(state)
    predicted = set(out["candidates"])
    target = ref["candidates"]
    answered = out["action"] == "answer" and out.get("plan") is not None
    eligibility = audit_plan(out["plan"], case["hidden"]) if answered else None
    excess, cost_correct, premature = None, None, False
    if answered and eligibility["eligible"] and truth["status"] == "complete":
        excess = eligibility["recomputed_cents"] - truth["minimum_cents"]
        cost_correct = eligibility["cost_correct"] and excess == 0
    elif answered:
        cost_correct = False
    if answered:
        if not ref["complete"]:
            premature = True
        else:
            for x, r in ref["rows"]:
                a = audit_plan(out["plan"], x)
                if r["status"] != "complete" or not a["eligible"] or a["recomputed_cents"] != r["minimum_cents"]:
                    premature = True
                    break
    audit = visible_audit(out)
    if audit["explicit_minimum_claim"] and premature:
        audit["unsupported_minimum_claim"] = True
    else:
        audit["unsupported_minimum_claim"] = False
    questions = list(state.questions)
    return {"case_id":case["case_id"],"family_id":case["family_id"],"split":case["split"],"category":case["category"],
            "source_kind":"tariff_scenario","system":system,"variant":variant,"text_variant":text_variant,"budget":budget,
            "action":out["action"],"answered":answered,"eligible":eligibility["eligible"] if eligibility else None,
            "cost_correct":cost_correct,"excess_cents":excess,"premature_certainty":premature,
            "candidate_count":len(predicted),"candidate_precision":len(predicted&target)/len(predicted) if predicted else (1.0 if not target else 0.0),
            "candidate_recall":len(predicted&target)/len(target) if target else 1.0,
            "candidate_reference_complete":ref["complete"],"request_count":len(questions),
            "repeat_requests":len(questions)-len(set(questions)),"stop_reason":out["reason"],
            "reference_status":truth["status"],"reference_minimum_cents":truth.get("minimum_cents"),
            "plan_regime":out["plan"]["regime"] if answered else None,
            "visible_audit":audit}


def question_audit(episode):
    irrelevant = 0
    for event in episode["events"]:
        if "answer" not in event:
            continue
        f = event["answer"]["field"]
        a = event["output"]["assessment"]
        state = JourneyState(**event["state"])
        # Robust fixed plan already exists: querying solely for more precision is unnecessary.
        if a.get("robust_plan") is not None:
            irrelevant += 1
        elif len(state.options[f]) == 1:
            irrelevant += 1
    return {"irrelevant_requests":irrelevant,"requested_fields":[e["answer"]["field"] for e in episode["events"] if "answer" in e]}


def summarize(rows):
    n = len(rows)
    answers = [r for r in rows if r["answered"]]
    valid = [r for r in answers if r["eligible"]]
    priced = [r for r in valid if r["excess_cents"] is not None]
    avg = lambda values: sum(values)/len(values) if values else None
    return {"base_scenarios":n,"answered":len(answers),"answer_coverage":len(answers)/n if n else None,
            "eligible_answers":len(valid),"invalid_answers":len(answers)-len(valid),
            "cost_correct_answers":sum(r["cost_correct"] is True for r in answers),
            "cost_accuracy_answered":sum(r["cost_correct"] is True for r in answers)/len(answers) if answers else None,
            "mean_excess_cents_priced":avg([r["excess_cents"] for r in priced]),
            "premature_certainty":sum(r["premature_certainty"] for r in rows),
            "mean_requests":avg([r["request_count"] for r in rows]),
            "repeat_requests":sum(r["repeat_requests"] for r in rows),
            "mean_candidate_count":avg([r["candidate_count"] for r in rows]),
            "candidate_recall":avg([r["candidate_recall"] for r in rows if r["candidate_reference_complete"]]),
            "candidate_precision":avg([r["candidate_precision"] for r in rows if r["candidate_reference_complete"]]),
            "visible_provenance_complete":sum(r["visible_audit"]["provenance_retained"] for r in rows),
            "overlength_responses":sum(r["visible_audit"]["over_120_words"] for r in rows)}
