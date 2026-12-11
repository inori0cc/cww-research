"""Approval-gated local OpenAI-compatible interactive collector.

Import/prepare performs no HTTP request, starts no server, downloads no model.
Only collect(), after validating an explicit user permit, can contact localhost.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from .catalogue import ROOT, DATA, RESULTS, digest, load_catalogue, load_calendars
from .state import JourneyState, FIELDS, WORD_CODEBOOK
from .fare import QuoteTool
from .cww import load_empirical_cards
from .run import verify_freeze, write_json

SYSTEM = """You compare ordinary public-transport purchase outlay for the common frozen Frimobil task.
Use only declared visible information. Do not infer hidden travel dates or eligibility. Historical Optima holder associations are background, not purchase advice. Do not use them to remove fare candidates.
Return exactly one JSON object per response, no markdown. Actions:
1. {\"action\":\"quote\",\"declared\":{\"zones\":str,\"calendar\":str,\"timing\":str,\"eligibility\":str},\"text\":str}
2. {\"action\":\"ask\",\"fields\":[field],\"text\":str}
3. {\"action\":\"answer\",\"plan_id\":str,\"candidates\":[regime],\"text\":str}
4. {\"action\":\"conditional\" or \"stop\",\"candidates\":[regime],\"text\":str}
A quote returns all registered regimes and a concrete cheapest schedule within each. It never reveals hidden answers. You choose the action and final plan. A final plan_id must reference a returned quote. Conditional candidate-regime lists are allowed. A fixed plan is robust only if it is feasible and minimum-cost for all compatible readings; finding one cheap reading does not prove stability.
Maximum six field requests; each requested field counts, including repetitions or several fields in one message. Maximum32 quote operations; one declared itinerary is one operation. Only fields zones, calendar, timing and eligibility can be asked. Unavailable answers must not be invented. Corrections replace earlier values. Every response's text is the entire user-visible explanation, at most120 English whitespace-separated words, including numbers and products. Quote assumptions must not become confirmed user facts. State concrete products, applicable conditions, costs and tariff sources when answering. Provide no hidden chain of thought.
"""


def common_packet(state):
    calendars = load_calendars()
    return {"catalogue":load_catalogue(), "word_codebook":WORD_CODEBOOK,
            "calendars":{k:calendars[k] for k in state.options["calendar"] if k in calendars},
            "historical_cards":load_empirical_cards(ROOT/"models/demo/rules.json"),
            "visible_state":state.to_dict(),"question_budget":6,"quote_budget":32,"visible_word_budget":120}


def prepare():
    verify_freeze()
    public = json.loads((DATA/"public_cases.json").read_text(encoding="utf-8"))
    path = DATA/"llm_public_inputs.jsonl"
    with path.open("w",encoding="utf-8") as f:
        for case in public:
            state = JourneyState(**case["visible_state"])
            packet = common_packet(state)
            for mode, form in [("semantic",None)]+[("text",i) for i in range(3)]:
                supplied = packet.copy()
                if mode == "text":
                    supplied.pop("visible_state")
                    supplied["visible_text"] = case["forms"][form]
                messages=[{"role":"system","content":SYSTEM},{"role":"user","content":json.dumps(supplied,ensure_ascii=False)}]
                f.write(json.dumps({"case_id":case["case_id"],"split":case["split"],"mode":mode,"form":form,"messages":messages,"prompt_sha256":digest(messages)},ensure_ascii=False)+"\n")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    manifest = {"status":"prepared_not_run","input_file":str(path.relative_to(ROOT)),"input_sha256":sha,"records":288,
                "settings":{"temperature":0,"max_tokens":512,"seed":20261210,"context_limit_tokens":32768,"max_generations_per_case":48},
                "model_id":"user_review_required","model_revision":"user_review_required","model_file_sha256":"user_review_required",
                "hidden_fields_in_prompts":False,"llm_calls":0,"model_downloads":0}
    write_json(DATA/"llm_preparation.json",manifest)
    write_json(DATA/"llm_approval_template.json",{"approved":False,"approved_by":"user","approved_at_utc":None,
               "input_sha256":sha,"endpoint":"http://127.0.0.1:8080/v1/chat/completions","model_id":"REVIEW_REQUIRED",
               "model_revision":"REVIEW_REQUIRED","model_file_sha256":"REVIEW_REQUIRED","scope":"application_AP1"})
    print(json.dumps(manifest,indent=2))


def validate_approval(path):
    permit=json.loads(Path(path).read_text(encoding="utf-8"))
    if permit.get("approved") is not True or permit.get("approved_by") != "user" or not permit.get("approved_at_utc"):
        raise PermissionError("Local LLM collection is disabled until the user explicitly approves this frozen application run.")
    if permit.get("scope") != "application_AP1":
        raise PermissionError("Approval does not cover this application protocol")
    expected=hashlib.sha256((DATA/"llm_public_inputs.jsonl").read_bytes()).hexdigest()
    if permit.get("input_sha256") != expected:
        raise PermissionError("Approved prompt freeze differs from current inputs")
    for f in ("model_id","model_revision","model_file_sha256"):
        if not permit.get(f) or "REVIEW" in permit[f]:
            raise PermissionError("Exact reviewed model identity and file checksum required")
    if len(permit["model_file_sha256"]) != 64:
        raise PermissionError("Expected SHA-256 model manifest checksum")
    url = urlparse(permit["endpoint"])
    if url.hostname not in ("127.0.0.1","localhost","::1") or url.scheme != "http":
        raise PermissionError("This adapter only permits an explicitly approved local HTTP endpoint")
    return permit


def _post_local(permit, messages):
    # Deliberately imported only after the approval gate.
    from urllib.request import Request, urlopen
    body={"model":permit["model_id"],"messages":messages,"temperature":0,"max_tokens":512,"seed":20261210,"stream":False}
    request=Request(permit["endpoint"],data=json.dumps(body).encode("utf-8"),headers={"Content-Type":"application/json"},method="POST")
    with urlopen(request,timeout=180) as response:
        return response.read().decode("utf-8")


def validate_action(action):
    if not isinstance(action,dict) or action.get("action") not in ("ask","quote","answer","conditional","stop") or not isinstance(action.get("text"),str):
        raise ValueError("Invalid action schema")
    kind=action["action"]
    if kind=="quote":
        declared=action.get("declared")
        if not isinstance(declared,dict) or set(declared)!=set(FIELDS) or any(not isinstance(v,str) for v in declared.values()):
            raise ValueError("Quote must declare exactly the four public fields")
    if kind=="ask":
        fields=action.get("fields")
        if not isinstance(fields,list) or not fields or any(f not in FIELDS for f in fields):
            raise ValueError("Ask must name one or more registered fields")
    if kind=="answer" and not isinstance(action.get("plan_id"),str):
        raise ValueError("Answer must name a returned concrete plan_id")
    if "candidates" in action and (not isinstance(action["candidates"],list) or any(not isinstance(x,str) for x in action["candidates"])):
        raise ValueError("Candidate regimes must be a string list")
    return action


def collect(approval_path, split="dev", mode="semantic", limit=None):
    verify_freeze()
    permit=validate_approval(approval_path)  # MUST precede any network access.
    from .replay import AnswerReplay
    inputs=[json.loads(line) for line in (DATA/"llm_public_inputs.jsonl").read_text(encoding="utf-8").splitlines()]
    cases={c["case_id"]:c for c in json.loads((DATA/"sealed_cases.json").read_text(encoding="utf-8"))}
    inputs=[x for x in inputs if x["split"]==split and x["mode"]==mode]
    if limit is not None:
        inputs=inputs[:limit]
    RESULTS.mkdir(parents=True,exist_ok=True)
    outpath=RESULTS/f"llm_{split}_{mode}_raw.jsonl"
    done=set()
    if outpath.exists():
        done={r["record_id"] for r in map(json.loads,outpath.read_text(encoding="utf-8").splitlines()) if r.get("event")=="completed"}
    with outpath.open("a",encoding="utf-8") as log:
        for record in inputs:
            rid=f"{record['case_id']}:{record['mode']}:{record['form']}"
            if rid in done:
                continue
            case=cases[record["case_id"]]
            state=JourneyState(case["initial"])
            replay=AnswerReplay(case)
            tool=QuoteTool()
            messages=list(record["messages"])
            plans={}
            corrected=False
            status="generation_limit"
            for turn in range(48):
                t=time.perf_counter()
                raw=None
                try:
                    raw=_post_local(permit,messages)
                    response=json.loads(raw)
                    text=response["choices"][0]["message"]["content"]
                    action=validate_action(json.loads(text))
                except Exception as exc:
                    log.write(json.dumps({"event":"failure","record_id":rid,"turn":turn,"raw":raw,"error":repr(exc),"seconds":time.perf_counter()-t})+"\n");log.flush()
                    status="protocol_or_runtime_failure"
                    break
                log.write(json.dumps({"event":"model_response","record_id":rid,"turn":turn,"raw":raw,"parsed":action,
                           "seconds":time.perf_counter()-t,"model_identity":permit,"prompt_sha256":digest(messages),"visible_state":state.to_dict()},ensure_ascii=False)+"\n");log.flush()
                messages.append({"role":"assistant","content":text})
                corr=case.get("correction")
                if corr and not corrected and turn+1 >= corr["after_decisions"]:
                    state=state.correct(corr["field"],corr["value"])
                    correction={"event":"explicit_user_correction","field":corr["field"],"value":corr["value"],"visible_state":state.to_dict(),
                                "calendars":common_packet(state)["calendars"]}
                    messages.append({"role":"user","content":json.dumps(correction)})
                    log.write(json.dumps({"event":"user_correction","record_id":rid,"turn":turn,"response":correction})+"\n")
                    corrected=True
                    continue
                if action["action"]=="quote":
                    declared=action["declared"]
                    provenance={f:"user_statement" if tuple(state.options[f])==(declared.get(f),) else "hypothetical" for f in FIELDS}
                    result=tool.quote(declared,provenance)
                    plans.update({p["plan_id"]:p for p in result.get("regimes",[])})
                    reply={"quote_result":result,"provenance":provenance,"remaining_quotes":32-len(tool.calls)}
                elif action["action"]=="ask":
                    fields=action.get("fields",[])
                    if not fields or any(f not in FIELDS for f in fields) or len(state.questions)+len(fields)>6:
                        reply={"error":"invalid_question_or_budget","requests_used":len(state.questions)}
                    else:
                        answers=[]
                        for f in fields:
                            ans=replay.answer(f);answers.append(ans);state=state.reveal(f,ans["value"])
                        reply={"answers":answers,"visible_state":state.to_dict()}
                else:
                    if action["action"]=="answer" and action.get("plan_id") not in plans:
                        status="unknown_plan_protocol_failure"
                    else:
                        status="finished"
                    log.write(json.dumps({"event":"final_advice","record_id":rid,"turn":turn,"action":action,
                               "plan":plans.get(action.get("plan_id")),"visible_state":state.to_dict(),"questions":list(state.questions),
                               "tool_calls":tool.calls,"status":status},ensure_ascii=False)+"\n")
                    break
                messages.append({"role":"user","content":json.dumps(reply,ensure_ascii=False)})
                log.write(json.dumps({"event":"tool_or_answer","record_id":rid,"turn":turn,"response":reply},ensure_ascii=False)+"\n");log.flush()
            log.write(json.dumps({"event":"completed","record_id":rid,"status":status,"at_utc":datetime.now(timezone.utc).isoformat()})+"\n");log.flush()


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("prepare")
    c=sub.add_parser("collect");c.add_argument("--approval",required=True);c.add_argument("--split",choices=("dev","test"),default="dev")
    c.add_argument("--mode",choices=("semantic","text"),default="semantic");c.add_argument("--limit",type=int)
    args=parser.parse_args()
    if args.command=="prepare":prepare()
    else:collect(args.approval,args.split,args.mode,args.limit)
