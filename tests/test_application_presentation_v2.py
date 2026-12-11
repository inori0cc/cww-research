"""Shared visible output checks; fixtures are synthetic and call no model."""
from copy import deepcopy
import importlib
import json

import pytest

from application.catalogue import load_catalogue
from application.state import JourneyState


def presentation():
    return importlib.import_module("application.presentation")


def fixture():
    state = JourneyState({"zones":["10"],"calendar":["first","second"],
                          "timing":["single"],"eligibility":["adult30_resident_first"]})
    plan = {"plan_id":"synthetic-selected","regime":"ordinary_mixed_z1",
            "purchases":[{"product":"frimobil_month_1","start":"2026-06-01","end":"2026-06-30",
                          "zones":["10"],"quantity":2,"unit_cents":7100},
                         {"product":"frimobil_single_full_1","start":"2026-07-02","end":"2026-07-02",
                          "zones":["10"],"quantity":1,"unit_cents":300,"start_minute":480,"end_minute":540}],
            "activations":["2026-07-03"],"total_cents":14500}
    call = {"operation":"quote","parameters":{k:v[0] for k,v in state.options.items()},
            "provenance":{k:"user_statement" if len(v)==1 else "hypothetical" for k,v in state.options.items()},
            "result":{"status":"quoted","regimes":[plan],"source_ids":["T651.4"],"tariff_version":"fixture"}}
    return state,plan,[call]


def test_no_selection_and_unknown_id_do_not_choose_a_quoted_plan():
    p=presentation();state,plan,calls=fixture()
    empty=p.build_shared_details(None,calls,state,load_catalogue())
    unknown=p.build_shared_details("absent",calls,state,load_catalogue())
    assert empty["status"]=="no_selection" and empty["data"] is None
    assert unknown["status"]=="unknown_plan" and unknown["data"] is None
    assert plan["plan_id"] not in empty["markdown"]
    assert "145.00" not in unknown["markdown"]


def test_details_preserve_dates_quantities_units_totals_and_sources():
    p=presentation();state,plan,calls=fixture();before=deepcopy(calls)
    result=p.build_shared_details(plan["plan_id"],calls,state,load_catalogue())
    data=result["data"]
    assert result["status"]=="rendered" and data["source_plan"]==plan
    assert data["purchases"][0]["quantity"]==2 and data["purchases"][0]["line_cents"]==14200
    assert data["total_cents"]==data["purchase_sum_cents"]==14500 and data["total_consistent"] is True
    assert data["activations"]==["2026-07-03"]
    assert all(x in result["markdown"] for x in ("CHF 71.00","CHF 142.00","CHF 145.00","08:00","09:00","2026-06-30","2026-07-03","T651.4"))
    assert calls==before


def test_old_quote_assumptions_are_classified_against_current_public_state():
    p=presentation();state,plan,calls=fixture()
    first=p.build_shared_details(plan["plan_id"],calls,state,load_catalogue())["data"]["quote_assumptions"][0]["fields"]
    assert first["zones"]["relation"]=="confirmed"
    assert first["calendar"]["relation"]=="compatible_unconfirmed"
    corrected=state.correct("calendar","second")
    changed=p.build_shared_details(plan["plan_id"],calls,corrected,load_catalogue())
    assert changed["data"]["quote_assumptions"][0]["fields"]["calendar"]["relation"]=="incompatible"
    assert "incompatible" in changed["markdown"]
    assert changed["data"]["source_plan"]==plan


def test_inconsistent_total_is_reported_without_repair():
    p=presentation();state,plan,calls=fixture();plan["total_cents"]=999
    result=p.build_shared_details(plan["plan_id"],calls,state,load_catalogue())
    assert result["data"]["total_cents"]==999
    assert result["data"]["purchase_sum_cents"]==14500
    assert result["data"]["total_consistent"] is False
    assert "CHF 9.99" in result["markdown"] and "mismatch" in result["markdown"].lower()


def test_presentation_never_calls_fare_solver_or_hidden_reference(monkeypatch):
    p=presentation();state,plan,calls=fixture();catalogue=load_catalogue()
    def forbidden(*args,**kwargs):raise AssertionError("presentation must use supplied public facts only")
    import application.fare as fare
    import application.reference as reference
    monkeypatch.setattr(fare,"quote_journey",forbidden)
    monkeypatch.setattr(reference,"audit_plan",forbidden)
    assert p.build_shared_details(plan["plan_id"],calls,state,catalogue)["status"]=="rendered"


def test_summary_states_each_monthly_interval_and_points_to_real_details():
    p=presentation();state,plan,calls=fixture()
    plan["purchases"][0]["quantity"]=1
    plan["purchases"].append({**plan["purchases"][0],"start":"2026-07-01","end":"2026-07-31"})
    result={"action":"answer","plan":plan,"assessment":{"historical_rule_cards":6},"reason":"stable_cost_and_coverage"}
    text=p.render_cww_summary(result,state)
    assert all(x in text for x in ("2026-06-01","2026-06-30","2026-07-01","2026-07-31","purchase details below"))
    assert len(text.split())<=120


@pytest.mark.parametrize("assessment",[
    {"complete_enumeration":False,"rows":[],"cost_range_cents":[0,0]},
    {"complete_enumeration":True,"rows":[{"minimum_cents":0}],"invalid":[{"errors":["missing"]}],"cost_range_cents":[0,0]},
])
def test_unestablished_or_partially_invalid_ranges_are_not_zero(assessment):
    p=presentation();state,_,_=fixture()
    result={"action":"ask","question":"calendar","assessment":assessment,"reason":"minimax_clarification"}
    text=p.render_cww_summary(result,state)
    assert "CHF 0.00" not in text
    assert "cannot yet be determined" in text


def test_established_zero_range_remains_a_real_zero():
    p=presentation();state,_,_=fixture()
    result={"action":"ask","question":"calendar","reason":"minimax_clarification",
            "assessment":{"complete_enumeration":True,"rows":[{"minimum_cents":0}],"invalid":[],"cost_range_cents":[0,0]}}
    assert "CHF 0.00" in p.render_cww_summary(result,state)


def test_saved_advice_separates_summary_and_shared_details_and_is_immutable(tmp_path):
    p=presentation();state,plan,calls=fixture()
    details=p.build_shared_details(plan["plan_id"],calls,state,load_catalogue())
    saved=p.write_visible_advice(tmp_path,"synthetic:semantic:None",2,"A short summary.",details)
    obj=json.loads((tmp_path/saved["json_file"]).read_text())
    assert obj["summary_text"]=="A short summary." and obj["shared_details"]==details
    assert "A short summary." in (tmp_path/saved["markdown_file"]).read_text()
    assert p.write_visible_advice(tmp_path,"synthetic:semantic:None",2,"A short summary.",details)==saved
    with pytest.raises(RuntimeError,match="differ"):
        p.write_visible_advice(tmp_path,"synthetic:semantic:None",2,"Changed summary.",details)
