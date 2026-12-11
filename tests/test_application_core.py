"""Checks target money, leakage, immutable state and valid stability claims."""
from copy import deepcopy
import json
import pytest
from application.catalogue import DATA, load_catalogue, dominance_checks, verify_sources
from application.state import JourneyState, make_journey, render_input, encode_text
from application.fare import QuoteTool, quote_journey, ticket_sessions, month_last, plan_covers
from application.reference import reference_costs, audit_plan
from application.cww import CWWAdvisor
from application.replay import run_episode
from application.validation import verify_freeze


def declared(zones="10",calendar="dense_20_o2",timing="separate_return"):
    return dict(zones=zones,calendar=calendar,timing=timing,eligibility="adult30_resident_first")


def test_sources_and_reduced_prices():
    c=load_catalogue()
    assert all(verify_sources().values())
    assert c["zones"]["1"]["single_reduced"] == 230 != 300/2
    assert c["zones"]["2"]["single_reduced"] == 320 != 540/2
    assert all(r["holds"] for r in dominance_checks())
    assert len(c["product_register"]) == 29


def test_single_validity_includes_completion_not_only_departure():
    assert ticket_sessions(((480,500),(540,560)),60) == [480,540]
    assert ticket_sessions(((480,500),(540,560)),120) == [480]
    assert ticket_sessions(((480,495),(510,525)),60) == [480]
    assert ticket_sessions(((480,490),(530,550)),60) == [480,530]


@pytest.mark.parametrize("start,last",[("2026-06-01","2026-06-30"),("2026-06-15","2026-07-14"),("2026-01-31","2026-02-28"),("2028-01-31","2028-02-29")])
def test_calendar_month(start,last):
    assert month_last(start)==last


@pytest.mark.parametrize("zones",["10","10+11"])
@pytest.mark.parametrize("calendar",["dense_1_o0","dense_5_o2","dense_20_o7","spaced_75_o2","dense_120_o14"])
@pytest.mark.parametrize("timing",["quick_return","edge_return","four_separate"])
def test_independent_price_and_coverage(zones,calendar,timing):
    x=declared(zones,calendar,timing)
    quote=quote_journey(make_journey(x))
    ref=reference_costs(x)
    assert {p["regime"]:p["total_cents"] for p in quote["regimes"]}==ref["costs"]
    for plan in quote["regimes"]:
        audit=audit_plan(plan,x)
        assert audit["eligible"] and audit["cost_correct"],audit


def test_hand_calculations_and_flexi_not_omitted():
    assert reference_costs(declared("10","dense_1_o0","quick_return"))["minimum_cents"]==300
    assert reference_costs(declared("10+11","dense_1_o0","four_separate"))["minimum_cents"]==1140
    assert reference_costs(declared("10+11","dense_5_o0","four_separate"))["minimum_cents"]==4100
    ref=reference_costs(declared("10+11","spaced_75_o0","four_separate"))
    assert ref["costs"]["ordinary_flexi100_z2"]==37400
    assert "ordinary_flexi100_z2" in ref["optimal_regimes"]


def test_known_day_ticket_tie_is_not_ten_percent_rule():
    # Three one-zone sessions cost exactly one day card; no 10% preference margin.
    j=make_journey(declared("10","dense_1_o0","four_separate"))
    j["daily_intervals"]=j["daily_intervals"][:3]
    p=quote_journey(j)["regimes"][0]
    assert p["total_cents"]==900
    assert p["purchases"][0]["product"]=="frimobil_day_full_1"


def test_state_immutable_and_reveal_narrows():
    original={f:[v] for f,v in declared().items()}
    original["timing"]=["quick_return","separate_return"]
    s=JourneyState(original)
    original["timing"].append("four_separate")
    assert len(s.options["timing"])==2
    with pytest.raises(TypeError):s.options["calendar"]=("bad",)
    after=s.reveal("timing","quick_return")
    assert set(after.options["timing"]) < set(s.options["timing"])
    with pytest.raises(ValueError):s.reveal("timing","invalid_overlap")


def test_no_hidden_answer_or_label_access():
    options={f:[v] for f,v in declared().items()};options["calendar"]=["dense_1_o2","dense_20_o2"]
    s1=JourneyState(options);s2=JourneyState(deepcopy(options))
    # Hidden values are held elsewhere and deliberately contradict each other.
    hidden_a={"calendar":"dense_1_o2","y_half":0};hidden_b={"calendar":"dense_20_o2","y_half":1}
    assert hidden_a!=hidden_b
    a=CWWAdvisor().act(s1);b=CWWAdvisor().act(s2)
    assert a==b
    assert a["action"]=="ask" and a["question"]=="calendar"


def test_stability_checks_every_interpretation():
    opt={f:[v] for f,v in declared("10+11","dense_1_o2","quick_return").items()}
    opt["timing"]=["quick_return","edge_return"]
    a=CWWAdvisor().act(JourneyState(opt))
    assert a["action"]=="answer" and a["assessment"]["complete_enumeration"]
    opt["zones"]=["10"]
    a=CWWAdvisor().act(JourneyState(opt))
    assert a["action"]=="ask" and a["assessment"]["status"]=="variable"


def test_budget_does_not_become_stability_certificate():
    opt={f:[v] for f,v in declared().items()};opt["calendar"]=["dense_1_o2","dense_20_o2"]
    a=CWWAdvisor(QuoteTool(limit=1)).act(JourneyState(opt),0)
    assert a["action"]=="conditional" and a["assessment"]["status"]=="computation_unfinished"


def test_tool_provenance_and_hidden_key_rejection():
    x=declared()
    with pytest.raises(ValueError):QuoteTool().quote(x,{})
    with pytest.raises(ValueError):QuoteTool().quote(x|{"hidden_answer":"ga"},{f:"user_statement" for f in x}|{"hidden_answer":"user_statement"})


def test_text_equivalence_correction_and_unavailable():
    s=JourneyState({f:[v] for f,v in declared().items()})
    assert all(encode_text(render_input(s,i)).options==s.options for i in range(3))
    changed=s.correct("calendar","dense_1_o2")
    assert changed.options["calendar"]==("dense_1_o2",)
    assert changed.events[-1]["type"]=="user_correction"
    missing=JourneyState({**s.to_dict()["options"],"calendar":["dense_1_o2","dense_20_o2"]}).reveal("calendar",None)
    assert CWWAdvisor().act(missing)["action"]=="stop"


def test_repricing_catches_wrong_prices_and_validity():
    x=declared()
    plan=quote_journey(make_journey(x))["regimes"][0]
    bad=deepcopy(plan);bad["purchases"][0]["unit_cents"]-=1
    assert not audit_plan(bad,x)["cost_correct"]
    bad=deepcopy(plan);bad["purchases"][0]["end"]="2027-12-31"
    assert not audit_plan(bad,x)["eligible"]


@pytest.mark.parametrize("calendar,card_start,card_end",[
    ("dense_1_o0","2025-06-01","2026-05-31"),
    ("dense_1_o0","2026-06-02","2027-06-01"),
    ("dense_2_o0","2025-06-02","2026-06-01"),
])
def test_reduced_tickets_require_half_fare_valid_on_every_travel_date(calendar,card_start,card_end):
    x=declared("10",calendar,"quick_return")
    plan=next(p for p in quote_journey(make_journey(x))["regimes"] if p["regime"]=="half_mixed_z1")
    card=next(p for p in plan["purchases"] if p["product"]=="half_fare_first")
    card.update(start=card_start,end=card_end)
    audit=audit_plan(plan,x)
    assert not audit["eligible"]
    assert not audit["cost_correct"]


def test_valid_half_fare_card_keeps_each_reduced_ticket_eligible():
    x=declared("10","dense_2_o0","quick_return")
    plan=next(p for p in quote_journey(make_journey(x))["regimes"] if p["regime"]=="half_mixed_z1")
    audit=audit_plan(plan,x)
    assert audit["eligible"] and audit["cost_correct"]
    assert audit["recomputed_cents"]==19460  # CHF190 card + 2 × CHF2.30 singles.


def test_frozen_scenario_sizes_and_public_separation():
    m=verify_freeze();assert m["base_scenarios"]==72
    data=json.loads((DATA/"public_cases.json").read_text(encoding="utf-8"))
    assert sum(x["split"]=="dev" for x in data)==24
    assert sum(x["split"]=="test" for x in data)==48
    assert all(len(x["forms"])==3 for x in data)
    assert not any("hidden" in x or "reference" in x or "correction" in x for x in data)
