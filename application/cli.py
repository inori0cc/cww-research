"""Public interactive demonstration. No sealed scenario/answer file is imported."""
from __future__ import annotations
import argparse
import json
from .state import JourneyState, encode_text
from .cww import CWWAdvisor, load_empirical_cards
from .catalogue import ROOT, load_catalogue

DEMO = "Zones: 10+11; Calendar: dense_1_o2 | dense_20_o2; Timing: separate_return; Eligibility: adult30_resident_first."


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--text",default=DEMO)
    p.add_argument("--answer",action="append",default=[],help="Declared answer field=value; repeat for multiple questions")
    p.add_argument("--interactive",action="store_true")
    p.add_argument("--show-plan",action="store_true")
    args=p.parse_args()
    state=encode_text(args.text)
    answers=dict(v.split("=",1) for v in args.answer)
    advisor=CWWAdvisor(empirical_cards=load_empirical_cards(ROOT/"models/demo/rules.json"))
    for i in range(7):
        result=advisor.act(state)
        print(f"\nVisible state {i}: "+json.dumps(state.to_dict(),ensure_ascii=False))
        print(result["visible_text"])
        if result["action"] != "ask":
            if args.show_plan and result["plan"]:
                print(json.dumps(result["plan"],indent=2,ensure_ascii=False))
            break
        f=result["question"]
        if f in answers:
            reply=answers.pop(f)
        elif args.interactive:
            reply=input(f"{f} ({' | '.join(state.options[f])}; blank = unavailable): ").strip()
        else:
            break
        state=state.reveal(f,reply or None)
    print(f"Quote operations: {len(advisor.tool.calls)}/32. Historical rules do not select fares.")
    for s in load_catalogue()["sources"]:
        print(s["id"]+": "+s["url"])


if __name__ == "__main__":main()
