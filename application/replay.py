"""Evaluator-side answer replay. Advisors receive state objects, never this store."""
from __future__ import annotations
from copy import deepcopy
from .state import JourneyState, encode_text
from .cww import CWWAdvisor, render_advice


class AnswerReplay:
    def __init__(self, case):
        self._answers = deepcopy(case["hidden"])
        self._unavailable = tuple(case["unavailable"])
        self._correction = deepcopy(case.get("correction"))
        self.revealed = []

    def answer(self, field):
        value = None if field in self._unavailable else self._answers[field]
        result = {"field":field,"value":value,"source_kind":"tariff_scenario","provenance":"scripted_user_answer"}
        self.revealed.append(result)
        return result


def run_episode(case, public=None, variant="main", empirical_cards=None, text_variant=None):
    state = encode_text(public["forms"][text_variant]) if text_variant is not None else JourneyState(deepcopy(case["initial"]))
    replay = AnswerReplay(case)
    advisor = CWWAdvisor(empirical_cards=empirical_cards, variant=variant)
    events = []
    corrected = False
    for step in range(10):
        action = advisor.act(state, request_budget=6)
        events.append({"step":step,"state":state.to_dict(),"request_count":len(state.questions),"output":action})
        correction = case.get("correction")
        if correction and not corrected and step+1 >= correction["after_decisions"]:
            state = state.correct(correction["field"], correction["value"])
            events[-1]["following_user_event"] = {"type":"explicit_correction", **correction}
            corrected = True
            continue
        if action["action"] != "ask":
            break
        answer = replay.answer(action["question"])
        events[-1]["answer"] = answer
        state = state.reveal(answer["field"], answer["value"])
    return {"case_id":case["case_id"],"variant":variant,"text_variant":text_variant,
            "events":events,"tools":advisor.tool.calls,"final_state":state.to_dict(),
            "historical_cards_loaded":len(empirical_cards or [])}


def checkpoint(episode, budget):
    eligible = [x for x in episode["events"] if x["request_count"] <= budget]
    event = deepcopy(eligible[-1])
    out = event["output"]
    if out["action"] == "ask":
        out.update({"action":"conditional","question":None,"reason":"question_budget_exhausted","plan":None})
        state = JourneyState(**event["state"])
        out["visible_text"] = render_advice(out, state, include_sources=episode["variant"] != "bare_decoder")
        out["visible_word_count"] = len(out["visible_text"].split())
    return event
