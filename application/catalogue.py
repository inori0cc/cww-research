"""Public, independently versioned tariffs. All money is in CHF cents."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "application"
RESULTS = ROOT / "results" / "application"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def load_catalogue(path=None):
    return json.loads(Path(path or DATA / "catalogue.json").read_text(encoding="utf-8"))


def load_calendars():
    return json.loads((DATA / "calendars.json").read_text(encoding="utf-8"))


def money(cents):
    return f"CHF {cents / 100:.2f}"


def verify_sources(catalogue=None):
    catalogue = catalogue or load_catalogue()
    return {s["id"]: hashlib.sha256((DATA / s["file"]).read_bytes()).hexdigest() == s["sha256"]
            for s in catalogue["sources"]}


def dominance_checks(catalogue=None):
    """Tariff-only proofs; never consult observed holder prevalence or case answers."""
    c = catalogue or load_catalogue()
    checks = []
    for z in (1, 2):
        p = c["zones"][str(z)]
        checks.extend([
            {"claim": f"two_flexi_{z}", "holds": 2 * p["flexi100"] > p["annual"],
             "lhs": 2 * p["flexi100"], "rhs": p["annual"]},
            {"claim": f"ga_annual_{z}", "holds": c["national"]["ga_annual"] > p["annual"]},
            {"claim": f"ga_month_{z}", "holds": c["national"]["ga_month"] > p["month"]},
            {"claim": f"ga_contract_{z}", "holds": 6*c["national"]["ga_monthly_payment"] > p["annual"]},
            {"claim": f"national_day_{z}", "holds": c["national"]["day_half"] > p["day_reduced"]},
            {"claim": f"national_multiday_{z}", "holds": c["national"]["six_days_half"] > 6*p["day_reduced"]},
            {"claim": f"plus_before_bonus_{z}", "holds": p["annual"] < min(x["deposit"] for x in c["plus"]),
             "reason": "Before deposit is exhausted, PLUS has no bonus; after that, annual is cheaper even if unused deposit is refunded."},
            {"claim": f"publibike_{z}", "holds": p["publibike_month"] > p["month"] and p["publibike_annual"] > p["annual"]},
        ])
    # Any one-zone season ticket plus connecting tickets for the second zone is
    # no cheaper than either a two-zone season or ordinary two-zone daily tickets.
    p, q = c["zones"]["1"], c["zones"]["2"]
    for period, max_days in (("week", 7), ("month", 31), ("annual", 365), ("flexi100", 100)):
        for reduced in (False, True):
            ext = p["single_reduced" if reduced else "single_full"]
            full_day = q["day_reduced" if reduced else "day_full"]
            holds = all(p[period] + n * ext >= min(q[period], n * full_day)
                        for n in range(1, max_days + 1))
            checks.append({"claim": f"split_zone_{period}_{reduced}", "holds": holds,
                           "reason": "Conservative extension cost uses only one single per used day; full-zone day cards dominate below the crossing."})
    return checks
