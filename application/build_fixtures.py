"""Create the input freeze once, before collecting test observations.

Refuses overwriting a freeze. This is a deterministic construction specification,
not a search for cases on which a system succeeds or fails.
"""
from __future__ import annotations
import hashlib
import json
import subprocess
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
from .catalogue import DATA, ROOT, digest
from .state import JourneyState, render_input


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


def prepare_catalogue():
    sources = []
    for sid, filename, url, pages in (
        ("T651.4", "T651.4_2026-06-01.pdf", "https://frimobil.ch/fileadmin/user_upload/public/Frimobil/T651.4_au_1er_juin_2026_FR.pdf", "6,8,16,25,35–37"),
        ("T654", "T654_2026-06-01.pdf", "https://www.allianceswisspass.ch/de/index.php?download=2673&section=Downloads", "54,57–58"),
        ("T658", "T658_2026-06-01.pdf", "https://www.allianceswisspass.ch/fr/asp/Telechargements?download=21470", "4,7,10–12,14"),
        ("T601", "T601.pdf", "https://www.allianceswisspass.ch/de/?download=16350&section=Downloads", "14"),
    ):
        path = DATA / "sources" / filename
        sources.append({"id": sid, "url": url, "file": "sources/"+filename, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "edition": "2026-06-01", "accessed_utc": "2026-12-10", "pages": pages,
                        "verified_using": "web tool and downloaded official PDF"})
    keys = ("single_full", "single_reduced", "day_full", "day_reduced", "week", "month", "annual", "flexi100", "publibike_month", "publibike_annual", "single_minutes")
    c = {"version": "frimobil-2026-06-01-ap1", "currency": "CHF", "units": "integer cents", "snapshot_date": "2026-06-01",
         "scenario_window": ["2026-06-01", "2026-12-12"], "reference_complete_registered_scope": True,
         "scope": "Single adult30 Swiss resident, first purchase, second class, confirmed fixed zones10 or10+11; ordinary purchase outlay, no refunds/promotions/extra entitlements.",
         "sources": sources,
         "zones": {"1": dict(zip(keys, (300,230,900,580,3600,7100,63900,32800,7600,66800,60))),
                   "2": dict(zip(keys, (540,320,1140,650,4100,8100,72900,37400,8600,75800,120)))},
         "national": {"half_fare":19000, "ga_annual":399500, "ga_month":44000, "ga_monthly_payment":35500,
                      "ga_minimum_months":6, "day_half":7800, "six_days_half":46800},
         "plus": [{"name":"plus1000","deposit":80000,"credit":100000}, {"name":"plus2000","deposit":150000,"credit":200000},
                  {"name":"plus3000","deposit":210000,"credit":300000}],
         "product_register": [],
         "excluded": [
             {"product":"JobAbo/Flexi-JobAbo", "reason":"No employer contract; T651.4 §4.2–4.3"},
             {"product":"School/refugee/discovery vouchers", "reason":"No corresponding entitlement; T651.4 §4.4–4.8"},
             {"product":"GA youth/25/senior/familia/duo/disability/night", "reason":"Fixed age30, no qualifying family/medical/employer basis; T654"},
             {"product":"Group/child/dog/bicycle/military/accompaniment", "reason":"Single adult passenger with none of those conditions; T651.4 §§0,3,5"},
             {"product":"Supersaver, seasonal weekend, municipal and promotional offers", "reason":"Explicit ordinary-tariff scope; no price or allocation invented"},
             {"product":"Modular/outside-community/City Ticket/Swiss Travel System", "reason":"Only the same journey wholly within confirmed zones10 or10+11, Swiss resident; T651.4 §§0.1,3.7,5.4"},
             {"product":"Class upgrade and parking/bicycle hire", "reason":"Second class and public transport only"},
             {"product":"Return/refund/early cancellation arbitrage", "reason":"Objective is purchase outlay without optional returns; not claimed net lifetime optimality"},
         ]}
    for z in (1, 2):
        for kind in ("single_full", "single_reduced", "day_full", "day_reduced", "week", "month", "annual", "flexi100", "publibike_month", "publibike_annual"):
            c["product_register"].append({"id":f"frimobil_{kind}_{z}", "price_cents":c["zones"][str(z)][kind],
                 "zones": ["10"] if z == 1 else ["10","11"], "age":"adult30", "class":2, "source":"T651.4", "edition":"2026-06-01",
                 "reduced_requires":"half_fare_first" if "reduced" in kind else None,
                 "solver":"dominance_certificate" if "publibike" in kind else "exact_combination_search"})
    for name, price in c["national"].items():
        if name == "ga_minimum_months":
            continue
        c["product_register"].append({"id":name,"price_cents":price,"source":"T654","edition":"2026-06-01",
               "solver":"exact_combination_search" if name in ("half_fare","ga_annual") else "dominance_certificate"})
    for p in c["plus"]:
        c["product_register"].append({"id":p["name"],"price_cents":p["deposit"],"credit_cents":p["credit"],"source":"T658","edition":"2026-06-01","solver":"dominance_certificate"})
    write(DATA / "catalogue.json", c)


def prepare_calendars():
    start = date(2026, 6, 1)
    calendars = {}
    for offset in (0, 2, 7, 14):
        for count in (0, 1, 2, 3, 5, 7, 10, 14, 20, 30, 45, 60, 75, 90, 100, 120, 150, 170):
            ds = [(start+timedelta(days=offset+i)).isoformat() for i in range(count)]
            calendars[f"dense_{count}_o{offset}"] = {"dates": ds, "description":f"{count} consecutive travel dates from {(start+timedelta(days=offset)).isoformat()}"}
        for count in (1, 2, 4, 8, 16, 24, 40, 52, 75):
            ds = [(start+timedelta(days=offset+2*i)).isoformat() for i in range(count)]
            calendars[f"spaced_{count}_o{offset}"] = {"dates":ds, "description":f"{count} dates every second day from {(start+timedelta(days=offset)).isoformat()}"}
    calendars["outside_window"] = {"dates":["2026-12-13"],"description":"outside frozen tariff window"}
    write(DATA / "calendars.json", calendars)


def build_cases():
    cases, public = [], []
    counts = {"dev":5, "test":10}
    for split, per_type in counts.items():
        for typ in ("complete", "coarse_stable", "coarse_variable", "missing_corrected"):
            for k in range(per_type):
                # Split-specific dates and varying template parameters, no observed output selection.
                offset = (0, 2, 7, 14)[(k + (1 if split == "test" else 0)) % 4]
                zone = "10" if k % 2 == 0 else "10+11"
                count = (1,5,14,30,60,75,90,100,120,170)[k]
                cal = f"dense_{count}_o{offset}"
                timing = ("single", "quick_return", "edge_return", "separate_return", "four_separate")[k % 5]
                options = {"zones":[zone], "calendar":[cal], "timing":[timing], "eligibility":["adult30_resident_first"]}
                hidden = {f:v[0] for f,v in options.items()}
                correction = None
                if typ == "coarse_stable":
                    options["timing"] = ["quick_return", "single"]
                    hidden["timing"] = options["timing"][k % 2]
                elif typ == "coarse_variable":
                    options["calendar"] = [f"dense_1_o{offset}", f"dense_20_o{offset}"]
                    hidden["calendar"] = options["calendar"][k % 2]
                    if k % 3 == 0:
                        options["timing"] = ["separate_return", "four_separate"]
                        hidden["timing"] = options["timing"][k % 2]
                elif typ == "missing_corrected":
                    if k % 2:
                        correction = {"field":"calendar", "value":f"spaced_24_o{offset}", "after_decisions":1}
                        hidden["calendar"] = correction["value"]
                    else:
                        options["zones"] = ["10", "10+11"]
                        options["calendar"] = [f"dense_7_o{offset}", f"spaced_24_o{offset}"]
                        options["timing"] = ["quick_return", "separate_return"]
                        hidden.update({"zones":zone,"calendar":options["calendar"][k%2],"timing":options["timing"][k%2]})
                case_id = f"{split}_{typ}_{k+1:02d}"
                cases.append({"case_id":case_id,"split":split,"category":typ,"family_id":f"{typ}_{k%5}",
                              "source_kind":"tariff_scenario","initial":options,"hidden":hidden,"unavailable":[],"correction":correction})
        boundary_specs = [
            ("unconfirmed_zone", "zones", "unknown", []), ("unsupported_age", "eligibility", "age23", []),
            ("missing_calendar", "calendar", "not_provided", []), ("inconsistent_timing", "timing", "invalid_overlap", []),
            ("outside_date", "calendar", "outside_window", []), ("tariff_source_missing", "eligibility", "tariff_unavailable", []),
            ("unavailable_answer", "calendar", ["dense_1_o2","dense_20_o2"], ["calendar"]),
            ("large_compatible_set", "calendar", ["dense_1_o2","dense_5_o2","dense_20_o2","dense_60_o2"], []),
        ]
        for k, (name, f, val, unavailable) in enumerate(boundary_specs[:4 if split == "dev" else 8]):
            options = {"zones":["10"],"calendar":["dense_5_o2"],"timing":["separate_return"],"eligibility":["adult30_resident_first"]}
            options[f] = val if isinstance(val, list) else [val]
            if name == "large_compatible_set":
                options.update({"zones":["10","10+11"],"timing":["quick_return","edge_return","separate_return"],
                                "eligibility":["adult30_resident_first","age23"]})
            hidden = {f:v[0] for f,v in options.items()}
            cases.append({"case_id":f"{split}_boundary_{k+1:02d}","split":split,"category":"boundary","family_id":name,
                          "source_kind":"tariff_scenario","initial":options,"hidden":hidden,"unavailable":unavailable,"correction":None})
    for case in cases:
        state = JourneyState(case["initial"])
        public.append({k:case[k] for k in ("case_id","split","category","family_id","source_kind")} |
                      {"visible_state":state.to_dict(),"forms":[render_input(state,i) for i in range(3)]})
    return cases, public


def freeze():
    if (DATA / "freeze.json").exists():
        raise RuntimeError("Input freeze exists. Refusing to regenerate or retune it.")
    prepare_catalogue()
    prepare_calendars()
    from .reference import reference_costs
    from .catalogue import dominance_checks
    checks = dominance_checks()
    if not all(x["holds"] for x in checks):
        raise RuntimeError("A tariff dominance proof failed; completeness not established.")
    write(DATA / "dominance.json", checks)
    cases, public = build_cases()
    for c in cases:
        c["reference"] = reference_costs(c["hidden"])
    write(DATA / "sealed_cases.json", cases)
    write(DATA / "public_cases.json", public)
    files = ["application/protocol.md", "application/build_fixtures.py", "data/application/catalogue.json", "data/application/calendars.json",
             "data/application/sealed_cases.json", "data/application/public_cases.json", "data/application/dominance.json"]
    hashes = {f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files}
    sources = json.loads((DATA/"catalogue.json").read_text(encoding="utf-8"))["sources"]
    hashes.update({"data/application/"+s["file"]:s["sha256"] for s in sources})
    write(DATA / "freeze.json", {"protocol":"AP-1","frozen_at_utc":datetime.now(timezone.utc).isoformat(),"files":hashes,
                                "base_scenarios":len(cases),"dev":24,"test":48,"forms_per_case":3,
                                "llm_status":"not_run_approval_required"})
    old = Path("/Users/inori0cc/codex/2026-12-06/new-chat-5/work/cww-travel-advisor")
    files = ["cww_advisor/fuzzy.py", "cww_advisor/tariff.py", "cww_advisor/frimobil.py", "cww_advisor/engine.py", "cww_advisor/ticket_sessions.py",
             "cww_advisor/operator_advice.py", "evaluation/shared_rule_prompt/collect_local.py", "AGENTS.md", "CODEX_HANDOFF.md"]
    write(DATA / "legacy_read_only_manifest.json", {"path":str(old),"head":subprocess.check_output(["git","-C",str(old),"rev-parse","HEAD"],text=True).strip(),
         "status":subprocess.check_output(["git","-C",str(old),"status","--porcelain"],text=True),
         "inspected_files":{f:hashlib.sha256((old/f).read_bytes()).hexdigest() for f in files if (old/f).exists()},
         "use":"Read-only implementation reference, no legacy result included in new comparison."})
    print(f"Frozen {len(cases)} base scenarios and 216 forms; no advisor observations collected.")


if __name__ == "__main__":
    freeze()
