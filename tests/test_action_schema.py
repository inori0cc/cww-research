"""Final LLM action schema checks; no model calls."""
import pytest
from application.validation import validate_action


@pytest.mark.parametrize("action",[{},[],{"action":"quote","text":""},{"action":"ask","text":"","fields":["y_ga"]},{"action":"answer","text":""}])
def test_malformed_actions_are_recordable_protocol_failures(action):
    with pytest.raises(ValueError):validate_action(action)


def test_multi_field_requests_are_explicit_not_one_round_cost():
    a=validate_action({"action":"ask","fields":["calendar","timing"],"text":"Please clarify both."})
    assert len(a["fields"])==2
