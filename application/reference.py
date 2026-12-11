"""Independent evaluator: no advisor, fare solver or question policy imports.

Shares frozen official prices and public date expansions, not selection code.
Forward shortest paths contrast with the quote tool's recursive backward DP.
"""
from __future__ import annotations
import calendar
from datetime import date, timedelta
from .catalogue import load_catalogue
from .state import make_journey


def _end_month(d):
    yr, mo = d.year + (d.month == 12), d.month % 12 + 1
    if d.day == 1:
        return date(yr, mo, 1) - timedelta(days=1)
    return date(yr, mo, min(d.day - 1, calendar.monthrange(yr, mo)[1]))


def _sessions(intervals, duration):
    # Exhaust all valid first-ticket groups rather than reuse the tool's greedy rule.
    n = len(intervals)
    dp = [0] + [10**9]*n
    for i in range(n):
        start = intervals[i][0]
        for j in range(i, n):
            if intervals[j][1] <= start + duration and intervals[j][0] < start+duration:
                dp[j+1] = min(dp[j+1], dp[i]+1)
            else:
                break
    if dp[-1] == 10**9:
        raise ValueError("Journey duration exceeds single validity")
    return dp[-1]


def reference_costs(declared, catalogue=None, calendars=None):
    c = catalogue or load_catalogue()
    j = make_journey(declared, calendars)
    if j["errors"]:
        return {"status": "ineligible_or_missing", "errors": j["errors"], "costs": {}, "optimal_regimes": []}
    days = [date.fromisoformat(x) for x in j["dates"]]
    p = c["zones"][str(len(j["zone_set"]))]
    n = len(days)
    n_single = _sessions(j["daily_intervals"], p["single_minutes"])
    costs = {}
    for half in (False, True):
        suffix = "reduced" if half else "full"
        daily = min(n_single*p[f"single_{suffix}"], p[f"day_{suffix}"])
        for flexi in (False, True):
            cap = 100 if flexi else 0
            inf = 10**12
            dp = [[inf]*(cap+1) for _ in range(n+1)]
            dp[0][0] = c["national"]["half_fare"]*half + p["flexi100"]*flexi
            for i, d in enumerate(days):
                targets = []
                for kind, end in (("week", d+timedelta(days=6)), ("month", _end_month(d))):
                    to = i+1
                    while to < n and days[to] <= end:
                        to += 1
                    targets.append((to, p[kind]))
                for used in range(cap+1):
                    cost = dp[i][used]
                    if cost == inf:
                        continue
                    dp[i+1][used] = min(dp[i+1][used], cost+daily)
                    if used < cap:
                        dp[i+1][used+1] = min(dp[i+1][used+1], cost)
                    for to, price in targets:
                        dp[to][used] = min(dp[to][used], cost+price)
            name = ("half_" if half else "ordinary_")+("flexi100" if flexi else "mixed")+f"_z{len(j['zone_set'])}"
            costs[name] = min(dp[-1])
    costs[f"frimobil_annual_{len(j['zone_set'])}"] = p["annual"]
    costs["ga_annual_adult"] = c["national"]["ga_annual"]
    minimum = min(costs.values())
    return {"status": "complete", "costs": costs, "minimum_cents": minimum,
            "optimal_regimes": sorted(k for k, v in costs.items() if v == minimum), "reference_incomplete": False}


def audit_plan(plan, declared, catalogue=None, calendars=None):
    """Reprice and verify every purchase against the frozen tariff and true itinerary."""
    c = catalogue or load_catalogue()
    j = make_journey(declared, calendars)
    if j["errors"]:
        return {"eligible": False, "cost_correct": False, "errors": j["errors"], "recomputed_cents": None}
    errors, total = [], 0
    buys = plan.get("purchases", [])
    half_cards = [b for b in buys if b["product"] == "half_fare_first"]
    for b in buys:
        name = b["product"]
        start, end = date.fromisoformat(b["start"]), date.fromisoformat(b["end"])
        price = None
        if b.get("quantity", 1) != 1:
            errors.append("unsupported_quantity")
        if name == "half_fare_first":
            price = c["national"]["half_fare"]
        elif name == "ga_annual_adult":
            price = c["national"]["ga_annual"]
        elif name.startswith("frimobil_"):
            parts = name.split("_")
            z = parts[-1]
            if z not in c["zones"] or len(b["zones"]) != int(z):
                errors.append("invalid_zone_product")
                continue
            p = c["zones"][z]
            kind = "_".join(parts[1:-1])
            price = p.get(kind)
            if "reduced" in kind and not any(
                card["start"] <= b["start"] and b["end"] <= card["end"]
                for card in half_cards
            ):
                errors.append("reduced_without_valid_half_fare")
            if kind.startswith("single") and (b.get("end_minute", 0)-b.get("start_minute", 0) != p["single_minutes"]):
                errors.append("single_validity_wrong")
            if kind.startswith(("single", "day")) and end != start:
                errors.append("daily_date_validity_wrong")
            if kind == "month" and end != _end_month(start):
                errors.append("month_validity_wrong")
            if kind == "week" and end != start+timedelta(days=6):
                errors.append("week_validity_wrong")
        if name in ("half_fare_first", "ga_annual_adult") or "annual" in name or "flexi100" in name:
            last = date(start.year+1,start.month,min(start.day,calendar.monthrange(start.year+1,start.month)[1]))-timedelta(days=1)
            if end != last:
                errors.append("annual_validity_wrong")
        if price is None:
            errors.append("unregistered_product")
        else:
            total += price
            if price != b["unit_cents"]:
                errors.append("wrong_unit_price")
    activations = set(plan.get("activations", []))
    if len(activations) > 100:
        errors.append("too_many_flexi_days")
    required = set(j["zone_set"])
    for d in j["dates"]:
        for start, end in j["daily_intervals"]:
            covered = False
            for b in buys:
                name = b["product"]
                if name == "half_fare_first" or not b["start"] <= d <= b["end"]:
                    continue
                if "reduced" in name and not any(card["start"] <= d <= card["end"] for card in half_cards):
                    continue
                if "all_frimobil" not in b["zones"] and not required <= set(b["zones"]):
                    continue
                if "flexi100" in name and d not in activations:
                    continue
                if "single" in name and not (b["start_minute"] <= start < b["end_minute"] and end <= b["end_minute"]):
                    continue
                covered = True
                break
            if not covered:
                errors.append("uncovered_journey")
    return {"eligible": not errors, "cost_correct": not errors and total == plan["total_cents"],
            "errors": sorted(set(errors)), "recomputed_cents": total}
