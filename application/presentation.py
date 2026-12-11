"""AP2 visible presentation; it selects no plan and reads no hidden answers.

Both systems use the same detail builder. Its inputs are the selected ID,
already-returned public quotes, the current public state and public catalogue.
The CWW summary below is a separate decoder, not a new decision policy.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from .catalogue import digest, money
from .state import FIELDS


PRESENTATION_VERSION = "AP2-shared-details-1"


def product_label(product):
    """Names of registered products; unknown IDs stay literal, never inferred."""
    named = {"half_fare_first":"Half Fare Travelcard (first purchase)",
             "ga_annual_adult":"adult GA annual pass"}
    if product in named:
        return named[product]
    for zones in (1, 2):
        names = {"single_full":"full-fare single", "single_reduced":"reduced-fare single",
                 "day_full":"full-fare day card", "day_reduced":"reduced-fare day card",
                 "week":"weekly pass", "month":"monthly pass", "annual":"annual pass",
                 "flexi100":"FlexiAbo (100 activation days)",
                 "publibike_month":"Frimobil plus PubliBike monthly pass",
                 "publibike_annual":"Frimobil plus PubliBike annual pass"}
        for key, label in names.items():
            if product == f"frimobil_{key}_{zones}":
                return f"{label} ({zones} {'zone' if zones == 1 else 'zones'})"
    return product


def _options(state):
    return state.options if hasattr(state, "options") else state["options"]


def _clock(minute):
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def _detail_markdown(data):
    lines = ["## Purchase details", "",
             f"Selected quoted plan: `{data['source_plan']['plan_id']}`; regime: `{data['source_plan']['regime']}`.",
             "These are the system's selected quote facts; this shared display does not select or repair a plan.", "",
             "| Product (registered ID) | Quantity | Dates (inclusive) | Zones | Time validity | Unit | Line total |",
             "| --- | ---: | --- | --- | --- | ---: | ---: |"]
    for purchase in data["purchases"]:
        window = (f"{_clock(purchase['start_minute'])}–{_clock(purchase['end_minute'])}; finish by expiry"
                  if "start_minute" in purchase and "end_minute" in purchase else "Within the listed dates")
        row = [f"{purchase['label']} (`{purchase['product']}`)", purchase["quantity"],
               f"{purchase['start']}–{purchase['end']}", ", ".join(purchase["zones"]) or "Not zone-limited by this item",
               window, money(purchase["unit_cents"]), money(purchase["line_cents"])]
        lines.append("| " + " | ".join(_cell(v) for v in row) + " |")
    if not data["purchases"]:
        lines.extend(["", "The selected quote contains no purchases."])
    lines.extend(["", f"Quoted total: **{money(data['total_cents'])}**. Sum of quantity × unit prices: {money(data['purchase_sum_cents'])}.",
                  "Amount check: consistent." if data["total_consistent"] else "Amount mismatch: the quoted total is preserved, not corrected.", ""])
    if data["activations"]:
        lines.append("Activate these quoted FlexiAbo travel dates before boarding: " + ", ".join(data["activations"]) + ".")
    else:
        lines.append("No FlexiAbo activation dates are selected in this quote.")
    lines.extend(["", "### Quote assumptions and current information", "",
                  "Confirmed means the current public field is a matching singleton. Compatible but unconfirmed means it is one of the remaining alternatives. Incompatible means the quote assumption conflicts with the current public information.", ""])
    for match in data["quote_assumptions"]:
        lines.append(f"Quote {match['quote_index'] + 1}; tariff version `{match['tariff_version']}`; original provenance retained:")
        for field, fact in match["fields"].items():
            relation = {"confirmed":"confirmed", "compatible_unconfirmed":"compatible but unconfirmed", "incompatible":"incompatible"}[fact["relation"]]
            lines.append(f"- {field}: `{fact['quoted_value']}` — {relation}; current alternatives: {', '.join(fact['current_options'])}; originally {fact['quote_provenance']}.")
        lines.append("")
    lines.extend(["### Applicability and sources", "", data["scope"], "",
                  "A single ticket must cover the whole journey, including completion before expiry. Reduced fares require a valid Half Fare Travelcard for the actual journey dates. FlexiAbo dates require activation before boarding. These restrictions do not certify that the system selected a correct plan.", ""])
    for source in data["sources"]:
        if source.get("url"):
            lines.append(f"- [{source['id']}]({source['url']}), edition {source.get('edition', 'not supplied')}.")
        else:
            lines.append(f"- {source['id']}: source metadata was not supplied.")
    return "\n".join(lines) + "\n"


def build_shared_details(plan_id, quote_calls, visible_state, catalogue):
    """Return status, selected_plan_id, data, markdown and canonical SHA256.

    No ID means no selection. An ID absent from earlier returned quotes remains
    missing. All matching quote assumptions are shown, including conflicts after
    an explicit user correction; none are promoted to confirmed facts.
    """
    payload = {"version":PRESENTATION_VERSION, "selected_plan_id":plan_id, "data":None}
    if plan_id is None:
        payload.update(status="no_selection", markdown="## Purchase details\n\nNo unique quoted purchase plan has been selected; no purchase details are supplied.\n")
    else:
        matches = [(i, call, p) for i, call in enumerate(quote_calls)
                   for p in call.get("result", {}).get("regimes", []) if p.get("plan_id") == plan_id]
        if not matches:
            payload.update(status="unknown_plan", markdown=f"## Purchase details\n\nThe selected ID `{plan_id}` was not returned by any prior quote. Purchase details are unavailable; no product or price is inferred.\n")
        else:
            plan = deepcopy(matches[0][2])
            # An ID must identify one unchanged quote object. This cannot be
            # resolved by silently picking a different schedule or price.
            if any(p != plan for _, _, p in matches):
                raise ValueError("Conflicting public quote objects share one selected plan ID")
            options = _options(visible_state)
            purchases = [{**deepcopy(p), "label":product_label(p["product"]),
                          "line_cents":p["quantity"] * p["unit_cents"]} for p in plan["purchases"]]
            assumptions = []
            source_ids = []
            for index, call, _ in matches:
                fields = {}
                for field in FIELDS:
                    value = call["parameters"][field]
                    allowed = list(options[field])
                    relation = "incompatible" if value not in allowed else "confirmed" if allowed == [value] else "compatible_unconfirmed"
                    fields[field] = {"quoted_value":value, "current_options":allowed, "relation":relation,
                                     "quote_provenance":call["provenance"][field]}
                assumptions.append({"quote_index":index, "quote_sha256":digest(call), "fields":fields,
                                    "parameters":deepcopy(call["parameters"]), "provenance":deepcopy(call["provenance"]),
                                    "tariff_version":call["result"].get("tariff_version"),
                                    "source_ids":deepcopy(call["result"].get("source_ids", []))})
                source_ids.extend(call["result"].get("source_ids", []))
            source_lookup = {s["id"]:s for s in catalogue["sources"]}
            total = sum(p["line_cents"] for p in purchases)
            counts = Counter()
            for purchase in purchases:
                counts[purchase["product"]] += purchase["quantity"]
            data = {"source_plan":plan, "purchases":purchases,
                    "product_totals":[{"product":k, "label":product_label(k), "quantity":v} for k, v in sorted(counts.items())],
                    "activations":deepcopy(plan["activations"]), "total_cents":plan["total_cents"],
                    "purchase_sum_cents":total, "total_consistent":total == plan["total_cents"],
                    "quote_assumptions":assumptions, "scope":catalogue["scope"],
                    "sources":[deepcopy(source_lookup.get(s, {"id":s})) for s in sorted(set(source_ids))]}
            payload.update(status="rendered", data=data, markdown=_detail_markdown(data))
    payload["sha256"] = digest(payload)
    return payload


def write_visible_advice(run_dir, record_id, turn, summary_text, shared_details):
    """Persist exactly the visible two-layer output; refuse differing rewrites."""
    run_dir = Path(run_dir)
    base = Path("visible_advice") / digest(record_id) / f"turn_{turn:03d}"
    data = {"record_id":record_id, "turn":turn, "summary_text":summary_text,
            "summary_word_count":len(summary_text.split()), "shared_details":shared_details,
            "interpretation":"Summary language and common purchase details are separate outputs; the common layer is not a system-specific language advantage."}
    texts = {"json":json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
             "md":"# Advice summary\n\n" + summary_text + "\n\n" + shared_details["markdown"]}
    result = {}
    for extension, text in texts.items():
        relative = base.with_suffix("." + extension)
        path = run_dir / relative
        raw = text.encode("utf-8")
        if path.exists() and path.read_bytes() != raw:
            raise RuntimeError("Saved visible advice differs; original artifact retained")
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        key = "json" if extension == "json" else "markdown"
        result[key + "_file"] = str(relative)
        result[key + "_sha256"] = hashlib.sha256(raw).hexdigest()
    return result


def _question_values(field, values):
    labels = {"10":"zone 10", "10+11":"zones 10 and 11", "unknown":"unconfirmed zones",
              "not_provided":"travel dates not supplied", "adult30_resident_first":"age 30, Swiss resident, first purchase",
              "age23":"age 23 (outside the registered age-30 task)", "tariff_unavailable":"applicable tariff unavailable",
              "single":"one journey daily", "quick_return":"a return completed within 45 minutes",
              "edge_return":"a return completed within 80 minutes", "separate_return":"morning and evening journeys",
              "four_separate":"four separate journeys daily", "invalid_overlap":"overlapping journey intervals"}
    return " or ".join(labels.get(v, v) for v in values)


def _unresolved_reason(result, state):
    reason = result.get("reason")
    reasons = {"question_budget_exhausted":"The field-request budget is exhausted; unresolved conditions remain.",
               "tool_budget":"The quote budget is exhausted before a complete comparison.",
               "more_than_16_compatible_readings":"More than 16 compatible readings remain; comparison is incomplete.",
               "canonical_plan_intersection_inconclusive":"A common concrete minimum-cost plan has not been established.",
               "variable":"Compatible readings require different minimum costs."}
    if reason in reasons:
        return reasons[reason]
    options = _options(state)
    if "age23" in options["eligibility"] or "tariff_unavailable" in options["eligibility"]:
        return "Some declared eligibility is outside the registered age-30 tariff evidence."
    if "unknown" in options["zones"]:
        return "The applicable Frimobil zones have not been confirmed."
    if "not_provided" in options["calendar"]:
        return "Travel dates have not been supplied."
    if "invalid_overlap" in options["timing"]:
        return "The declared journey intervals overlap and need correction."
    return "The declared compatible conditions do not yet establish a complete purchase recommendation."


def render_cww_summary(result, state):
    """Decode existing AP2 CWW decisions; never add questions, quotes or plans."""
    if result["action"] == "answer":
        plan = result["plan"]
        groups = {}
        for purchase in plan["purchases"]:
            groups.setdefault(purchase["product"], []).append(purchase)
        descriptions = []
        for product, purchases in sorted(groups.items()):
            quantity = sum(p["quantity"] for p in purchases)
            part = f"{quantity} × {product_label(product)}"
            if any(word in product for word in ("month", "week", "annual", "flexi100")) or product == "half_fare_first":
                part += ": " + "; ".join(dict.fromkeys(f"{p['start']}–{p['end']}" for p in purchases))
            elif "single" in product:
                part += " for remaining declared journeys"
            descriptions.append(part)
        text = "Buy " + "; ".join(descriptions) + "." if descriptions else "No tickets are needed for the declared empty itinerary."
        text += f" Total: {money(plan['total_cents'])}. The same plan is cheapest and covers all compatible readings."
        if any("single" in p for p in groups):
            text += " Singles must cover the entire journey."
        if plan["activations"]:
            text += " Activate listed travel days before boarding."
        text += " See purchase details below for exact dates, validity and activations."
    elif result["action"] == "ask":
        field = result["question"]
        text = f"Please confirm {field}: {_question_values(field, _options(state)[field])}."
        assessment = result["assessment"]
        known = assessment.get("complete_enumeration") and assessment.get("rows") and not assessment.get("invalid") and "cost_range_cents" in assessment
        if known:
            lo, hi = assessment["cost_range_cents"]
            text += f" Declared minimum costs range from {money(lo)} to {money(hi)}."
        else:
            text += " The full cost range cannot yet be determined."
        text += " No final purchase plan is established."
    else:
        text = "No final purchase recommendation. " + _unresolved_reason(result, state)
    text += " Tariff scope: age 30, Swiss resident, first purchase, second class, confirmed zones; ordinary tariffs, no refunds. Sources: T651.4/T654/T601/T658, 2026-06-01."
    if result["assessment"].get("historical_rule_cards"):
        text += " Historical patterns are background only."
    return text
