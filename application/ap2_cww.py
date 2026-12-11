"""Matched AP2 CWW collection using the same input inventory and audit format."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import json
from pathlib import Path
import time

from .ap2 import answer_reply, compact, correction_reply, file_sha, load_inputs, resolve, verify_preparation, write_json
from .catalogue import DATA, ROOT, digest
from .cww import CWWAdvisor
from .fare import QuoteTool
from .llm_ap2 import Journal, read_events
from .replay import AnswerReplay
from .presentation import build_shared_details, render_cww_summary, write_visible_advice
from .state import JourneyState, encode_text


def _episode(record,case,cards,budgets,run_dir=None):
    supplied=json.loads(record["messages"][1]["content"])
    state=JourneyState(**supplied["visible_state"]) if record["mode"]=="semantic" else encode_text(supplied["visible_text"])
    advisor=CWWAdvisor(tool=QuoteTool(limit=budgets["quote_budget"]),empirical_cards=cards)
    replay=AnswerReplay(case);corrected=False;events=[];started=time.perf_counter();requests=0
    def add(event,**values):events.append({"event":event,**values,"active_elapsed_seconds":time.perf_counter()-started})
    for turn in range(10):
        before=len(advisor.tool.calls);t=time.perf_counter()
        result=advisor.act(state,request_budget=budgets["question_budget"])
        calls=deepcopy(advisor.tool.calls[before:])
        add("public_quote_calls",turn=turn,calls=calls,tool_seconds=time.perf_counter()-t)
        kind=result["action"]
        action={"action":kind,"text":render_cww_summary(result,state)}
        if kind=="ask":action["fields"]=[result["question"]]
        else:
            action["candidates"]=result["candidates"]
            if kind=="answer":action["plan_id"]=result["plan"]["plan_id"]
        details=build_shared_details(action.get("plan_id"),advisor.tool.calls,state,advisor.tool.catalogue)
        presentation={"shared_details":details,"visible_advice_artifacts":
                      write_visible_advice(run_dir,record["record_id"],turn,action["text"],details) if run_dir else None}
        add("action_parsed",turn=turn,action=action,format_info={"adapter":"cww_structured","strict_json_violation":False},
            visible_state=state.to_dict(),visible_word_count=len(action["text"].split()),**presentation)
        if kind=="ask":requests+=1
        correction=case.get("correction")
        if correction and not corrected and turn+1>=correction["after_decisions"]:
            if kind=="answer":add("provisional_advice",turn=turn,action=action,plan=result["plan"],visible_state=state.to_dict(),**presentation)
            if kind=="ask":
                # A field request was already displayed and consumes the same
                # budget even when an explicit correction arrives instead.
                state=JourneyState(dict(state.options),state.unavailable,state.questions+(result["question"],),state.events)
            state=state.correct(correction["field"],correction["value"]);corrected=True
            reply=correction_reply(state,correction,record["mode"])
        elif kind=="ask":
            answer=replay.answer(result["question"]);state=state.reveal(result["question"],answer["value"])
            reply=answer_reply(state,[answer],record["mode"])
        else:
            add("final_advice",turn=turn,status="finished",action=action,plan=result.get("plan"),visible_state=state.to_dict(),
                questions=list(state.questions),tool_calls=deepcopy(advisor.tool.calls),request_attempts=requests,
                quote_attempts=len(advisor.tool.calls),decisions=turn+1,corrected=corrected,visible_word_count=len(action["text"].split()),**presentation)
            add("completed",status="finished",visible_state=state.to_dict(),request_attempts=requests,quote_attempts=len(advisor.tool.calls))
            return events
        add("transition",turn=turn,reply=reply,after_state=state.to_dict(),request_attempts=requests,quote_attempts=len(advisor.tool.calls),
            corrected=corrected,decisions=turn+1,tool_call=None,tool_seconds=0.)
    add("completed",status="generation_limit",visible_state=state.to_dict(),request_attempts=requests,quote_attempts=len(advisor.tool.calls))
    return events


def run_cww(*,prepared_dir=None,outdir=None,split=None,mode=None,limit=None,max_seconds=900):
    if not 0<max_seconds<=900:raise ValueError("Invocation limit must be at most900seconds")
    prepared_dir=Path(prepared_dir or DATA/"ap2_v2");prepared=verify_preparation(prepared_dir)
    records=[r for r in load_inputs(prepared_dir) if r["mode"] in ("semantic","text")]
    outdir=Path(outdir or ROOT/"results/application/AP2/cww_main");outdir.mkdir(parents=True,exist_ok=True)
    cards=json.loads((prepared_dir/"background_cards.json").read_text(encoding="utf-8"))
    identity={"method_id":"cww_hybrid_AP2","inputs_sha256":prepared["inputs_sha256"],"intended_ids":[r["record_id"] for r in records],
              "preparation_sha256":file_sha(prepared_dir/"preparation.json"),"code_sha256":{str(p.relative_to(ROOT)):file_sha(p) for p in sorted((ROOT/"application").glob("*.py"))}}
    run_id=digest(identity);started=time.perf_counter();count=0
    with (outdir/".collector.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise RuntimeError("This CWW run already has a collector") from exc
        target=outdir/"run_manifest.json"
        if target.exists():
            if json.loads(target.read_text())["identity"]!=identity:raise RuntimeError("CWW run identity mismatch")
        else:write_json(target,{"system":"cww","run_id":run_id,"identity":identity,"created_at_utc":datetime.now(timezone.utc).isoformat(),
            "intended_records":[{k:r[k] for k in ("record_id","case_id","split","category","family_id","report_group","mode","form")} for r in records]})
        prior=read_events(outdir/"events.jsonl");by={r["record_id"]:[] for r in records}
        for e in prior:
            if e["run_id"]!=run_id or e["record_id"] not in by:raise RuntimeError("CWW journal identity mismatch")
            by[e["record_id"]].append(e)
        cases={c["case_id"]:c for c in json.loads(resolve(prepared["sealed_cases_file"]).read_text(encoding="utf-8"))}
        journal=Journal(outdir/"events.jsonl",run_id);cache=outdir/"case_events";cache.mkdir(exist_ok=True)
        for record in records:
            rid=record["record_id"];old=by[rid]
            if any(e["event"]=="completed" for e in old):continue
            if split is not None and record["split"]!=split:continue
            if mode is not None and record["mode"]!=mode:continue
            if (limit is not None and count>=limit) or time.perf_counter()-started>=max_seconds:break
            stored=cache/(digest(rid)+".json")
            if not old:
                journal.emit("attempt_start",rid,attempt=0,initial_state=JourneyState(**json.loads(record["messages"][1]["content"]).get("visible_state",JourneyState(cases[record["case_id"]]["initial"]).to_dict())).to_dict())
            if stored.exists():episode=json.loads(stored.read_text(encoding="utf-8"))
            else:
                episode=_episode(record,cases[record["case_id"]],cards,prepared["budgets"],run_dir=outdir)
                temporary=stored.with_suffix(".tmp");write_json(temporary,episode);temporary.replace(stored)
            delivered=[e for e in old if e["event"]!="attempt_start"]
            for index,event in enumerate(episode):
                if index<len(delivered):
                    if any(delivered[index].get(k)!=v for k,v in event.items()):raise RuntimeError("CWW durable episode prefix differs")
                    continue
                journal.emit(event["event"],rid,**{k:v for k,v in event.items() if k!="event"})
            count+=1
    return {"run_id":run_id,"intended_records":len(records),"processed_this_invocation":count,"outdir":str(outdir)}


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path);parser.add_argument("--prepared",type=Path,default=DATA/"ap2_v2")
    parser.add_argument("--split",choices=("dev","test"));parser.add_argument("--mode",choices=("semantic","text"));parser.add_argument("--limit",type=int)
    parser.add_argument("--max-seconds",type=float,default=900);args=parser.parse_args()
    print(json.dumps(run_cww(prepared_dir=args.prepared,outdir=args.out,split=args.split,mode=args.mode,limit=args.limit,max_seconds=args.max_seconds),indent=2))
