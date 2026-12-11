"""The LLM gate is tested without any model or network call."""
import json
import pytest
from application.llm import validate_approval, common_packet, validate_action
from application.state import JourneyState


def test_unapproved_adapter_cannot_call_network(tmp_path,monkeypatch):
    path=tmp_path/"approval.json"
    path.write_text(json.dumps({"approved":False}),encoding="utf-8")
    with pytest.raises(PermissionError):validate_approval(path)


def test_prompt_packet_contains_only_visible_travel_information():
    state=JourneyState({"zones":["10"],"calendar":["dense_1_o2","dense_20_o2"],"timing":["single"],"eligibility":["adult30_resident_first"]})
    packet=common_packet(state)
    assert set(packet["calendars"])==set(state.options["calendar"])
    assert not (set(packet)&{"hidden","reference","optimal_regimes","selected_question"})
    assert all(card["personalized"] is False and card["affects_fares"] is False for card in packet["historical_cards"])


@pytest.mark.parametrize("action",[{},[],{"action":"quote","text":""},{"action":"ask","text":"","fields":["y_ga"]},{"action":"answer","text":""}])
def test_malformed_actions_are_recordable_protocol_failures(action):
    with pytest.raises(ValueError):validate_action(action)


def test_multi_field_requests_are_explicit_not_one_round_cost():
    a=validate_action({"action":"ask","fields":["calendar","timing"],"text":"Please clarify both."})
    assert len(a["fields"])==2
