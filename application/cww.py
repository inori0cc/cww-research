"""CWW-inspired hybrid: compatible words, minimax questions, sourced rendering.

Historical holder rules are background only; money comes from public tariff tools.
"""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from .catalogue import money, digest
from .fare import QuoteTool, plan_covers
from .state import FIELDS, make_journey


def load_empirical_cards(path=None):
    if not path or not Path(path).is_file():
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    rules = data if isinstance(data, list) else data.get("rules", [])
    return [{"source_kind": "empirical_rule", "scope": "historical Optima holder association; training_fit_only if demo model",
             "rule": r, "personalized": False, "affects_fares": False} for r in rules]


class CWWAdvisor:
    def __init__(self, tool=None, empirical_cards=None, variant="main"):
        self.tool = tool or QuoteTool()
        self.cards = empirical_cards or []
        self.variant = variant
        self._quotes = {}

    def assess(self, state):
        complete = state.completions()
        if complete is None:
            return {"status": "computation_unfinished", "candidates": [], "rows": [], "robust_plan": None,
                    "reason": "more_than_16_compatible_readings", "complete_enumeration": False}
        if self.variant == "first_reading":
            complete = complete[:1]
        rows, invalid = [], []
        for x in complete:
            key = digest(x)
            if key not in self._quotes:
                provenance = {f: "user_statement" if len(state.options[f]) == 1 else "hypothetical" for f in FIELDS}
                self._quotes[key] = self.tool.quote(x, provenance)
            q = self._quotes[key]
            if q["status"] == "tool_budget_exhausted":
                return {"status": "computation_unfinished", "candidates": [], "rows": rows, "robust_plan": None,
                        "reason": "tool_budget", "complete_enumeration": False}
            if q["status"] != "quoted":
                invalid.append({"declared": x, "errors": q.get("errors", [])})
                continue
            minimum = min(p["total_cents"] for p in q["regimes"])
            winners = [p for p in q["regimes"] if p["total_cents"] == minimum]
            rows.append({"declared": x, "minimum_cents": minimum, "winners": winners,
                         "optimal_regimes": sorted(p["regime"] for p in winners), "quote_key": key})
        candidates = sorted({x for row in rows for x in row["optimal_regimes"]})
        robust = None
        if not invalid and rows:
            plans = {p["plan_id"]: p for row in rows for p in row["winners"]}
            for _, p in sorted(plans.items()):
                if all(p["total_cents"] == r["minimum_cents"] and plan_covers(p, make_journey(r["declared"], self.tool.calendars)) for r in rows):
                    robust = p
                    break
        if invalid:
            status = "necessary_information_missing" if rows else "outside_scope_or_missing"
        elif robust:
            status = "stable"
        elif len({r["minimum_cents"] for r in rows}) > 1:
            status = "variable"
        else:
            status = "computation_unfinished"
        return {"status": status, "candidates": candidates, "rows": rows, "invalid": invalid,
                "robust_plan": robust, "complete_enumeration": self.variant != "first_reading",
                "reason": "canonical_plan_intersection_inconclusive" if status == "computation_unfinished" else status,
                "cost_range_cents": [min((r["minimum_cents"] for r in rows), default=0),
                                     max((r["minimum_cents"] for r in rows), default=0)],
                "historical_rule_cards": len(self.cards), "historical_rules_affect_fares": False}

    def choose_question(self, state, assessment):
        fields = [f for f in FIELDS if len(state.options[f]) > 1 and f not in state.unavailable]
        if not fields:
            return None, []
        if self.variant == "fixed_questions":
            return fields[0], [{"field": fields[0], "selection": "fixed_order"}]
        # Eligibility is logically prior to minimax cost-risk calculations.
        priority = [f for f in ("eligibility", "zones") if f in fields and
                    (f == "eligibility" or any(x not in ("10", "10+11") for x in state.options[f]))]
        if priority:
            return priority[0], [{"field": priority[0], "selection": "eligibility_first"}]
        scores = []
        for f in fields:
            counts, risks = [], []
            for v in state.options[f]:
                branch = [r for r in assessment["rows"] if r["declared"][f] == v]
                names = {n for r in branch for n in r["optimal_regimes"]}
                costs = [r["minimum_cents"] for r in branch]
                counts.append(len(names))
                risks.append(max(costs, default=0)-min(costs, default=0))
            scores.append({"field": f, "worst_candidate_count": max(counts, default=0),
                           "worst_cost_range_cents": max(risks, default=0)})
        scores.sort(key=lambda d: (d["worst_candidate_count"], d["worst_cost_range_cents"], FIELDS.index(d["field"])))
        return scores[0]["field"], scores

    def act(self, state, request_budget=6):
        a = self.assess(state)
        unanswered = [f for f in FIELDS if len(state.options[f]) > 1 and f not in state.unavailable]
        force_questions = self.variant == "fixed_questions" and unanswered
        if a["robust_plan"] and not force_questions:
            action, question, reason = "answer", None, "stable_cost_and_coverage"
        elif len(state.questions) >= request_budget:
            action, question, reason = "conditional", None, "question_budget_exhausted"
        else:
            question, scores = self.choose_question(state, a)
            a["question_scores"] = scores
            action = "ask" if question else "stop"
            reason = "minimax_clarification" if question else a["reason"]
        result = {"action": action, "question": question, "reason": reason, "candidates": a["candidates"],
                  "plan": a["robust_plan"] if action == "answer" else None,
                  "assessment": a, "state_id": state.state_id,
                  "provenance": ["user_statement", "design_assumption", "tariff_fact"] + (["empirical_rule"] if self.cards else [])}
        result["visible_text"] = render_advice(result, state, include_sources=self.variant != "bare_decoder")
        result["visible_word_count"] = len(result["visible_text"].split())
        return result


def render_advice(result, state, include_sources=True):
    if result["action"] == "answer":
        p = result["plan"]
        counts = Counter(b["product"] for b in p["purchases"])
        product_text = "; ".join(f"{n} × {k}" for k, n in sorted(counts.items())) or "no ticket (no journeys)"
        text = f"Buy {product_text}. Total purchase cost: {money(p['total_cents'])}."
        if p["activations"]:
            text += f" Activate {len(p['activations'])} registered travel days before boarding."
        text += " The same concrete purchase plan covers every declared compatible reading at minimum cost."
        if counts:
            if any("single" in k for k in counts):
                minutes = 60 if tuple(state.options["zones"]) == ("10",) else 120
                text += f" Singles last {minutes} minutes; each journey must finish before expiry."
            if any("week" in k for k in counts):
                text += " Weekly passes cover seven consecutive days."
            if any("month" in k for k in counts):
                text += " Monthly passes cover one calendar month from their start date."
            if any("flexi100" in k for k in counts):
                text += " FlexiAbo allows 100 activated days within one year."
    elif result["action"] == "ask":
        text = f"Please confirm {result['question']}: {' or '.join(state.options[result['question']])}."
        lo, hi = result["assessment"].get("cost_range_cents", [0, 0])
        text += f" The declared readings give minimum costs from {money(lo)} to {money(hi)}; a final purchase plan is not yet established."
    else:
        text = f"No final purchase recommendation. Reason: {result['reason']}."
        if result["candidates"]:
            text += " Possible regimes: " + ", ".join(result["candidates"]) + "."
    if include_sources:
        text += " Conditions: age 30, resident, second class, first purchase, confirmed Frimobil zones, ordinary tariffs, no refunds. Sources: T651.4/T654/T601/T658, 2026-06-01 snapshot."
    if result["assessment"].get("historical_rule_cards") and include_sources:
        text += " Historical Optima holder patterns are background only."
    return text
