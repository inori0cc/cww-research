"""Shared declared-input quote tool; never imports replay, reference or cases."""
from __future__ import annotations

from bisect import bisect_right
from calendar import monthrange
from copy import deepcopy
from datetime import date, timedelta
from functools import lru_cache
from .catalogue import load_catalogue, digest
from .state import make_journey, FIELDS


def month_last(start):
    d = date.fromisoformat(start)
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    if d.day == 1:
        return (date(y, m, 1) - timedelta(days=1)).isoformat()
    return date(y, m, min(d.day - 1, monthrange(y, m)[1])).isoformat()


def year_last(start):
    d = date.fromisoformat(start)
    return (date(d.year + 1, d.month, min(d.day, monthrange(d.year+1, d.month)[1])) - timedelta(days=1)).isoformat()


def ticket_sessions(intervals, minutes):
    """Greedy equal-duration interval cover; every journey must finish in validity."""
    sessions = []
    expiry = -1
    for start, end in sorted(intervals):
        if end - start > minutes:
            raise ValueError("One journey exceeds single-ticket validity")
        if start >= expiry or end > expiry:
            sessions.append(start)
            expiry = start + minutes
    return sessions


def item(product, start, end, zones, cents, quantity=1, **extra):
    return {"product": product, "start": start, "end": end, "zones": list(zones),
            "unit_cents": int(cents), "quantity": quantity, **extra}


def quote_journey(journey, catalogue=None):
    c = catalogue or load_catalogue()
    if journey["errors"]:
        return {"status": "ineligible_or_missing", "errors": journey["errors"], "regimes": []}
    dates, zones = journey["dates"], journey["zone_set"]
    z = len(zones)
    p = c["zones"][str(z)]
    intervals = journey["daily_intervals"]
    sessions = ticket_sessions(intervals, p["single_minutes"])
    n = len(dates)
    states_computed = 0
    regimes = []
    for half, flexi in ((False, False), (True, False), (False, True), (True, True)):
        suffix = "reduced" if half else "full"
        single, dayprice = p[f"single_{suffix}"], p[f"day_{suffix}"]
        daily_price = min(len(sessions) * single, dayprice)
        daykind = "single" if len(sessions) * single < dayprice else "day"
        @lru_cache(None)
        def solve(i, remaining):
            if i == n:
                return (0, ())
            d = dates[i]
            later_cost, later = solve(i+1, remaining)
            options = [(daily_price + later_cost, ((daykind, i, i+1),) + later)]
            if remaining:
                cost, tail = solve(i+1, remaining-1)
                options.append((cost, (("activate", i, i+1),) + tail))
            for kind, last in (("week", (date.fromisoformat(d)+timedelta(days=6)).isoformat()),
                               ("month", month_last(d))):
                j = bisect_right(dates, last)
                cost, tail = solve(j, remaining)
                options.append((p[kind] + cost, ((kind, i, j),) + tail))
            return min(options, key=lambda x: (x[0], len(x[1]), x[1]))
        cost, actions = solve(0, 100 if flexi else 0)
        states_computed += solve.cache_info().currsize
        purchases, activations = [], []
        first = dates[0] if dates else "2026-06-01"
        if half:
            purchases.append(item("half_fare_first", first, year_last(first), [], c["national"]["half_fare"]))
            cost += c["national"]["half_fare"]
        if flexi:
            purchases.append(item(f"frimobil_flexi100_{z}", first, year_last(first), zones, p["flexi100"]))
            cost += p["flexi100"]
        for kind, i, j in actions:
            d = dates[i]
            if kind == "activate":
                activations.append(d)
            elif kind == "single":
                for minute in sessions:
                    purchases.append(item(f"frimobil_single_{suffix}_{z}", d, d, zones, single,
                                          start_minute=minute, end_minute=minute+p["single_minutes"]))
            elif kind == "day":
                purchases.append(item(f"frimobil_day_{suffix}_{z}", d, d, zones, dayprice))
            else:
                end = (date.fromisoformat(d)+timedelta(days=6)).isoformat() if kind == "week" else month_last(d)
                purchases.append(item(f"frimobil_{kind}_{z}", d, end, zones, p[kind]))
        regime = ("half_" if half else "ordinary_") + ("flexi100" if flexi else "mixed") + f"_z{z}"
        plan = {"regime": regime, "purchases": purchases, "activations": activations, "total_cents": cost}
        plan["plan_id"] = digest(plan)[:20]
        regimes.append(plan)
    for name, price, zonevalues in ((f"frimobil_annual_{z}", p["annual"], zones),
                                     ("ga_annual_adult", c["national"]["ga_annual"], ["all_frimobil"])):
        plan = {"regime": name, "purchases": [item(name, "2026-06-01", "2027-05-31", zonevalues, price)],
                "activations": [], "total_cents": price}
        plan["plan_id"] = digest(plan)[:20]
        regimes.append(plan)
    return {"status": "quoted", "regimes": regimes, "source_ids": ["T651.4", "T654", "T601", "T658"],
            "tariff_version": c["version"], "dp_states": states_computed,
            "declared": deepcopy(journey["declared"]), "reference_incomplete": False}


def plan_covers(plan, journey):
    """Pure coverage check; used to require one concrete plan to cover every reading."""
    if journey["errors"]:
        return False
    dates, zones = journey["dates"], set(journey["zone_set"])
    purchases = plan["purchases"]
    half = any(p["product"] == "half_fare_first" for p in purchases)
    if len(set(plan.get("activations", []))) > 100:
        return False
    for d in dates:
        flex = any("flexi100" in p["product"] and zones <= set(p["zones"]) and p["start"] <= d <= p["end"] for p in purchases)
        if flex and d in plan.get("activations", []):
            continue
        for start, end in journey["daily_intervals"]:
            covered = False
            for p in purchases:
                name = p["product"]
                if name == "half_fare_first":
                    continue
                if "reduced" in name and not half:
                    continue
                if not (zones <= set(p["zones"]) or "all_frimobil" in p["zones"]):
                    continue
                if not p["start"] <= d <= p["end"] or "flexi100" in name:
                    continue
                if "single" in name and not (p["start_minute"] <= start and end <= p["end_minute"] and start < p["end_minute"]):
                    continue
                covered = True
                break
            if not covered:
                return False
    return True


class QuoteTool:
    """Same public tool for CWW and future LLM; counts each complete query."""
    def __init__(self, catalogue=None, calendars=None, limit=32):
        self.catalogue = catalogue or load_catalogue()
        self.calendars = calendars
        self.limit = limit
        self.calls = []

    def quote(self, declared, provenance):
        if set(declared) != set(FIELDS):
            raise ValueError("Quote accepts only the four public declared fields")
        if len(self.calls) >= self.limit:
            return {"status": "tool_budget_exhausted", "regimes": []}
        if set(provenance) != set(declared) or any(v not in ("user_statement", "hypothetical") for v in provenance.values()):
            raise ValueError("Every declared field requires public provenance")
        j = make_journey(declared, self.calendars)
        result = quote_journey(j, self.catalogue)
        self.calls.append({"operation": "quote", "parameters": deepcopy(declared), "provenance": deepcopy(provenance),
                           "query_scale": 1, "result": deepcopy(result)})
        return result
