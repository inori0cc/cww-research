"""Identity-bound AP2 collector with injectable, locally owned runtime.

No model is loaded, downloaded or contacted by import/preparation. The root
runtime supplies token_counter(messages)->int and transport(permit,messages)
returning a complete OpenAI-style dict or its original JSON string. Transport
owns an enforceable generation deadline; this collector also records elapsed
deadline violations and checks context/case limits without removing history.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import json
import importlib.metadata
import os
import platform
from pathlib import Path
import re
import time

from .ap2 import (VERSION, answer_reply, compact, correction_reply, file_sha,
                  load_inputs, resolve, verify_preparation, write_json)
from .catalogue import DATA, ROOT, digest
from .fare import QuoteTool
from .validation import validate_action
from .replay import AnswerReplay
from .presentation import build_shared_details, write_visible_advice
from .state import FIELDS, JourneyState


def _unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise ValueError("Duplicate JSON member: "+key)
        result[key]=value
    return result


def parse_action(text):
    """One complete JSON object or one sole json fence; no semantic repair."""
    if not isinstance(text,str):raise ValueError("Model content must be a string")
    stripped=text.strip();wrapped=False
    match=re.fullmatch(r"```json\s*([\s\S]*?)\s*```",stripped,flags=re.IGNORECASE)
    if match:stripped=match.group(1);wrapped=True
    action=json.loads(stripped,object_pairs_hook=_unique_object)
    validate_action(action)
    required={"quote":{"action","declared","text"},"ask":{"action","fields","text"},
              "answer":{"action","plan_id","candidates","text"},
              "conditional":{"action","candidates","text"},"stop":{"action","candidates","text"}}
    if set(action)!=required[action["action"]]:raise ValueError("Missing or unregistered action fields; no fields are inferred")
    return action,{"adapter":"sole_json_fence" if wrapped else "single_json_object","strict_json_violation":wrapped}


def validate_permit(path,prepared_dir):
    permit=json.loads(Path(path).read_text(encoding="utf-8"));prepared=verify_preparation(prepared_dir)
    auth=permit.get("authorization",{})
    if permit.get("scope")!="application_AP2" or auth.get("authorized") is not True or auth.get("source")!="user_explicit_instruction" or not auth.get("reference"):
        raise PermissionError("AP2 requires the already-given user authorization to be recorded with its source")
    if permit.get("identity_verified_by")!="agent":raise PermissionError("Checkpoint identity is agent-verified; do not claim user checksum review")
    for field in ("model_id","model_revision","method_id","backend"):
        if not isinstance(permit.get(field),str) or not permit[field]:raise ValueError("Missing method identity: "+field)
    for field in ("model_file_sha256","tokenizer_sha256","chat_template_sha256"):
        if not re.fullmatch(r"[a-f0-9]{64}",str(permit.get(field,""))):raise ValueError("Exact model/tokenizer identity required: "+field)
    runtime_files=permit.get("runtime_files_sha256")
    if not isinstance(runtime_files,dict) or not runtime_files:raise ValueError("Runtime backend, entry point and dependency-file identities are required")
    for path,expected in runtime_files.items():
        actual=resolve(path)
        if not actual.is_file() or file_sha(actual)!=expected:raise RuntimeError("runtime file identity mismatch: "+path)
    dependencies=permit.get("runtime_dependencies")
    if not isinstance(dependencies,dict) or "python" not in dependencies:raise ValueError("Actual runtime dependency versions, including python, are required")
    for name,expected in dependencies.items():
        try:actual=platform.python_version() if name=="python" else importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError as exc:raise RuntimeError("Missing runtime dependency: "+name) from exc
        if actual!=expected:raise RuntimeError("runtime dependency identity mismatch: "+name)
    if permit.get("inputs_sha256")!=prepared["inputs_sha256"]:raise ValueError("Permit does not match prepared public inputs")
    for field in ("max_new_tokens","context_window_tokens","max_generations","generation_timeout_seconds","case_timeout_seconds"):
        if not isinstance(permit.get(field),(int,float)) or isinstance(permit[field],bool) or permit[field]<=0:raise ValueError("Positive runtime budget required: "+field)
    if permit.get("temperature")!=0:raise ValueError("Registered AP2 generation is greedy (temperature0)")
    if int(permit["max_new_tokens"])!=permit["max_new_tokens"] or int(permit["max_generations"])!=permit["max_generations"]:raise ValueError("Integer token/generation budgets required")
    if permit["max_new_tokens"]>=permit["context_window_tokens"]:raise ValueError("Output reservation must fit the context window")
    ids=permit.get("intended_ids")
    if not isinstance(ids,list) or not ids or len(ids)!=len(set(ids)):raise ValueError("Explicit unique intended IDs are required")
    inputs={r["record_id"]:r for r in load_inputs(prepared_dir)}
    if set(ids)-set(inputs):raise ValueError("Intended ID is absent from frozen inputs")
    if any(inputs[i]["mode"] not in ("semantic","text") for i in ids):raise ValueError("Natural-language supplement is deferred and not part of current AP2")
    if permit.get("phase")=="pilot":
        if len(ids)>12 or any(inputs[i]["split"]!="dev" for i in ids):raise ValueError("Adaptation pilot is at most12 development consultations")
    elif permit.get("phase")=="main":
        expected={i for i,r in inputs.items() if r["mode"] in ("semantic","text")}
        if set(ids)!=expected:raise ValueError("Main run must retain all intended semantic/registered-text consultations")
    else:raise ValueError("Run phase must be pilot or main")
    return permit,prepared,[inputs[i] for i in ids]


def read_events(path):
    path=Path(path)
    if not path.exists():return []
    result=[]
    with path.open(encoding="utf-8") as stream:
        for lineno,line in enumerate(stream,1):
            try:result.append(json.loads(line))
            except json.JSONDecodeError as exc:raise RuntimeError(f"Incomplete/corrupt journal at line{lineno}; original bytes retained, no automatic retry") from exc
    return result


class Journal:
    def __init__(self,path,run_id):
        self.path=Path(path);self.run_id=run_id

    def emit(self,event,record_id,**values):
        record={"event":event,"run_id":self.run_id,"record_id":record_id,"at_utc":datetime.now(timezone.utc).isoformat(),**values}
        with self.path.open("a",encoding="utf-8") as stream:
            stream.write(compact(record)+"\n");stream.flush();os.fsync(stream.fileno())
        return record


class Consultation:
    """Evaluator-side replay state; only messages cross the runtime boundary."""
    def __init__(self,record,case,budgets):
        self.record=record;self.state=JourneyState(deepcopy(case["initial"]));self.replay=AnswerReplay(case)
        self.correction=deepcopy(case.get("correction"));self.corrected=False;self.decisions=0
        self.tool=QuoteTool(limit=budgets["quote_budget"]);self.plans={};self.budgets=budgets
        self.request_attempts=0;self.quote_attempts=0
        self.messages=deepcopy(record["messages"])

    def restore(self,transition):
        self.state=JourneyState(**transition["after_state"]);self.corrected=transition["corrected"]
        self.decisions=transition["decisions"];self.request_attempts=transition["request_attempts"];self.quote_attempts=transition["quote_attempts"]
        call=transition.get("tool_call")
        if call:
            self.tool.calls.append(call)
            self.plans.update({p["plan_id"]:p for p in call["result"].get("regimes",[])})
        self.messages.append({"role":"user","content":compact(transition["reply"])})

    def apply(self,action):
        kind=action["action"];tool_call=None;provisional=None;tool_seconds=0.
        if kind!="quote":self.decisions+=1
        if kind=="ask":
            self.request_attempts+=len(action["fields"])
            if self.request_attempts>self.budgets["question_budget"]:return self.final(action,"question_budget_exhausted")
        if kind!="quote" and self.correction and not self.corrected and self.decisions>=self.correction["after_decisions"]:
            if kind=="answer":provisional={"action":action,"plan":self.plans.get(action["plan_id"]),"visible_state":self.state.to_dict()}
            self.state=self.state.correct(self.correction["field"],self.correction["value"]);self.corrected=True
            reply=correction_reply(self.state,self.correction,self.record["mode"])
        elif kind=="quote":
            self.quote_attempts+=1
            if self.quote_attempts>self.budgets["quote_budget"]:return self.final(action,"quote_budget_exhausted")
            declared=action["declared"]
            provenance={f:"user_statement" if tuple(self.state.options[f])==(declared[f],) else "hypothetical" for f in FIELDS}
            if any(declared[f] not in self.state.options[f] for f in FIELDS):
                reply={"error":"quote_must_use_visible_confirmed_or_compatible_values","provenance":provenance}
            else:
                started=time.perf_counter();result=self.tool.quote(declared,provenance);tool_seconds=time.perf_counter()-started
                tool_call=deepcopy(self.tool.calls[-1]) if self.tool.calls else None
                self.plans.update({p["plan_id"]:p for p in result.get("regimes",[])})
                # Full public reply: no regime, product/date, activation, eligibility
                # or source fact is removed for context convenience.
                reply={"quote_result":result,"provenance":provenance}
            reply["remaining_quotes"]=self.budgets["quote_budget"]-self.quote_attempts
        elif kind=="ask":
            fields=action["fields"]
            answers=[]
            for field in fields:
                ans=self.replay.answer(field);answers.append(ans);self.state=self.state.reveal(field,ans["value"])
            reply=answer_reply(self.state,answers,self.record["mode"])
        else:
            return self.final(action,"unknown_plan_protocol_failure" if kind=="answer" and action["plan_id"] not in self.plans else "finished")
        return {"kind":"transition","reply":reply,"after_state":self.state.to_dict(),"tool_call":tool_call,"tool_seconds":tool_seconds,
                "decisions":self.decisions,"corrected":self.corrected,"request_attempts":self.request_attempts,
                "quote_attempts":self.quote_attempts,"provisional_advice":provisional}

    def final(self,action,status):
        return {"kind":"final","status":status,"action":action,"plan":self.plans.get(action.get("plan_id")),
                "visible_state":self.state.to_dict(),"questions":list(self.state.questions),"tool_calls":deepcopy(self.tool.calls),
                "request_attempts":self.request_attempts,"quote_attempts":self.quote_attempts,"decisions":self.decisions,
                "corrected":self.corrected,"visible_word_count":len(action["text"].split())}


def _run_one(record,case,permit,prepared,prior,journal,token_counter,transport,invocation_deadline):
    rid=record["record_id"];session=Consultation(record,case,prepared["budgets"])
    if any(e["event"]=="completed" for e in prior):return
    if not any(e["event"]=="attempt_start" for e in prior):
        journal.emit("attempt_start",rid,attempt=0,phase=permit["phase"],initial_state=session.state.to_dict(),prompt_sha256=record["prompt_sha256"])
    previous_seconds=max((e.get("active_elapsed_seconds",0.) for e in prior),default=0.)
    started=time.perf_counter();elapsed=lambda:previous_seconds+time.perf_counter()-started
    def complete(status):
        journal.emit("completed",rid,status=status,active_elapsed_seconds=elapsed(),visible_state=session.state.to_dict(),
                     request_attempts=session.request_attempts,quote_attempts=session.quote_attempts)
    for turn in range(int(permit["max_generations"])):
        events=[e for e in prior if e.get("turn")==turn]
        responses=[e for e in events if e["event"]=="model_response"]
        transitions=[e for e in events if e["event"]=="transition"]
        finals=[e for e in events if e["event"]=="final_advice"]
        if len(responses)>1 or len(transitions)>1 or len(finals)>1:raise RuntimeError("Duplicate durable turn; original journal retained")
        if responses:
            saved=responses[0]
            if digest(saved["raw"])!=saved["raw_sha256"]:raise RuntimeError("Raw response hash mismatch")
            raw=saved["raw"]
        else:
            if any(e["event"]=="request_started" for e in events):
                complete("interrupted_unknown_outcome");return
            if elapsed()>=permit["case_timeout_seconds"]:complete("case_timeout");return
            if time.perf_counter()+permit["generation_timeout_seconds"]>=invocation_deadline:
                journal.emit("batch_pause",rid,turn=turn,reason="preserve_full_generation_deadline",active_elapsed_seconds=elapsed())
                return False
            input_tokens=token_counter(deepcopy(session.messages))
            if not isinstance(input_tokens,int) or isinstance(input_tokens,bool) or input_tokens<1:raise ValueError("Tokenizer must return a positive exact token count")
            if input_tokens+permit["max_new_tokens"]>permit["context_window_tokens"]:
                journal.emit("context_stop",rid,turn=turn,input_tokens=input_tokens,reserved_output_tokens=permit["max_new_tokens"],
                             context_window_tokens=permit["context_window_tokens"],prompt_sha256=digest(session.messages),active_elapsed_seconds=elapsed())
                complete("context_limit");return
            if elapsed()>=permit["case_timeout_seconds"]:complete("case_timeout");return
            if time.perf_counter()+permit["generation_timeout_seconds"]>=invocation_deadline:
                journal.emit("batch_pause",rid,turn=turn,reason="preserve_full_generation_deadline",active_elapsed_seconds=elapsed());return False
            effective_timeout=min(permit["generation_timeout_seconds"],permit["case_timeout_seconds"]-elapsed())
            request={"model":permit["model_id"],"messages":deepcopy(session.messages),"temperature":permit["temperature"],
                     "max_tokens":permit["max_new_tokens"],"seed":permit.get("seed",20261210),"stream":False}
            journal.emit("request_started",rid,turn=turn,request=request,input_tokens=input_tokens,
                         prompt_sha256=digest(session.messages),effective_generation_timeout_seconds=effective_timeout,active_elapsed_seconds=elapsed())
            t=time.perf_counter()
            try:
                call_permit=deepcopy(permit);call_permit["generation_timeout_seconds"]=effective_timeout
                returned=transport(call_permit,deepcopy(session.messages))
                raw=returned if isinstance(returned,str) else compact(returned)
            except Exception as exc:
                journal.emit("transport_error",rid,turn=turn,error=repr(exc),seconds=time.perf_counter()-t,active_elapsed_seconds=elapsed())
                complete("transport_failure");return
            seconds=time.perf_counter()-t
            journal.emit("model_response",rid,turn=turn,raw=raw,raw_sha256=digest(raw),seconds=seconds,active_elapsed_seconds=elapsed())
            if seconds>permit["generation_timeout_seconds"]:complete("generation_timeout_observed");return
        try:
            response=json.loads(raw);choices=response["choices"]
            if not isinstance(choices,list) or len(choices)!=1:raise ValueError("Exactly one response choice is required")
            if choices[0].get("finish_reason")=="timeout" or response.get("local_execution",{}).get("timed_out"):
                journal.emit("backend_timeout",rid,turn=turn,raw_retained=True,active_elapsed_seconds=elapsed())
                complete("generation_timeout");return
            if elapsed()>=permit["case_timeout_seconds"]:complete("case_timeout");return
            content=choices[0]["message"]["content"]
            action,format_info=parse_action(content)
        except (ValueError,TypeError,KeyError,IndexError) as exc:
            journal.emit("parse_failure",rid,turn=turn,error=repr(exc),strict_json_violation=True,active_elapsed_seconds=elapsed())
            complete("protocol_failure");return
        details=build_shared_details(action.get("plan_id") if action["action"]=="answer" else None,
                                     session.tool.calls,session.state,session.tool.catalogue)
        artifacts=write_visible_advice(journal.path.parent,rid,turn,action["text"],details)
        presentation={"shared_details":details,"visible_advice_artifacts":artifacts}
        if not any(e["event"]=="action_parsed" for e in events):
            journal.emit("action_parsed",rid,turn=turn,action=action,format_info=format_info,visible_word_count=len(action["text"].split()),
                         visible_state=session.state.to_dict(),usage=response.get("usage"),finish_reason=choices[0].get("finish_reason"),
                         **presentation,active_elapsed_seconds=elapsed())
        session.messages.append({"role":"assistant","content":content})
        if finals:
            saved=finals[0]
            session.state=JourneyState(**saved["visible_state"])
            session.request_attempts=saved["request_attempts"];session.quote_attempts=saved["quote_attempts"]
            session.decisions=saved["decisions"];session.corrected=saved["corrected"]
            complete(finals[0]["status"]);return
        if transitions:session.restore(transitions[0]);continue
        try:result=session.apply(action)
        except Exception as exc:
            journal.emit("interaction_failure",rid,turn=turn,error=repr(exc),active_elapsed_seconds=elapsed());complete("interaction_failure");return
        if result["kind"]=="final":
            journal.emit("final_advice",rid,turn=turn,**result,**presentation,active_elapsed_seconds=elapsed());complete(result["status"]);return
        if result["provisional_advice"]:
            journal.emit("provisional_advice",rid,turn=turn,**result["provisional_advice"],**presentation,active_elapsed_seconds=elapsed())
        journal.emit("transition",rid,turn=turn,**result,active_elapsed_seconds=elapsed())
        session.messages.append({"role":"user","content":compact(result["reply"])})
    complete("generation_limit")


def collect(permit_path,split=None,mode=None,limit=None,*,token_counter,transport,prepared_dir=None,outdir=None,
            max_records_this_invocation=None,max_seconds=900):
    """Collect the frozen intended cohort. A bounded invocation can resume it.

    Completed failures are retained, not retried. A pending dispatched request
    with no saved response is an unknown outcome, not permission to regenerate.
    """
    if not callable(token_counter) or not callable(transport):raise TypeError("A local tokenizer and transport must be explicitly injected")
    if not isinstance(max_seconds,(int,float)) or not 0<max_seconds<=900:raise ValueError("Each invocation must be bounded by at most900seconds")
    if limit is not None:
        if max_records_this_invocation is not None and limit!=max_records_this_invocation:raise ValueError("Conflicting invocation limits")
        max_records_this_invocation=limit
    if max_records_this_invocation is not None and (not isinstance(max_records_this_invocation,int) or max_records_this_invocation<1):raise ValueError("Positive invocation record limit required")
    if split not in (None,"dev","test") or mode not in (None,"semantic","text"):raise ValueError("Unknown invocation filter")
    invocation_deadline=time.perf_counter()+max_seconds
    prepared_dir=Path(prepared_dir or DATA/"ap2_v2")
    permit,prepared,records=validate_permit(permit_path,prepared_dir)
    outdir=Path(outdir or ROOT/"results/application/AP2"/permit["method_id"]);outdir.mkdir(parents=True,exist_ok=True)
    code={str(p.relative_to(ROOT)):file_sha(p) for p in sorted((ROOT/"application").glob("*.py"))}
    identity={"adapter_version":VERSION,"permit":permit,"preparation_sha256":file_sha(prepared_dir/"preparation.json"),"code_sha256":code,
              "intended_ids":[r["record_id"] for r in records],"prompt_sha256":{r["record_id"]:r["prompt_sha256"] for r in records}}
    run_id=digest(identity);manifest_path=outdir/"run_manifest.json"
    with (outdir/".collector.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise RuntimeError("This run already has an active collector") from exc
        if manifest_path.exists():
            previous=json.loads(manifest_path.read_text(encoding="utf-8"))
            if previous["run_id"]!=run_id or previous["identity"]!=identity:raise RuntimeError("Run identity mismatch; use a separately named run and retain original observations")
        else:
            write_json(manifest_path,{"run_id":run_id,"identity":identity,"created_at_utc":datetime.now(timezone.utc).isoformat(),
                "intended_records":[{k:r[k] for k in ("record_id","case_id","split","category","family_id","report_group","mode","form")} for r in records],
                "authorization_note":"User authorized continuation; agent, not user, verified the recorded model/tokenizer checksums",
                "retry_policy":"No automatic retries or outcome-conditioned reruns; interrupted dispatched requests without responses remain failures"})
        events=read_events(outdir/"events.jsonl");by=defaultdict(list)
        for e in events:
            if e.get("run_id")!=run_id:raise RuntimeError("Journal contains another run identity")
            by[e["record_id"]].append(e)
        cases={c["case_id"]:c for c in json.loads(resolve(prepared["sealed_cases_file"]).read_text(encoding="utf-8"))}
        journal=Journal(outdir/"events.jsonl",run_id);processed=0
        for record in records:
            if split is not None and record["split"]!=split:continue
            if mode is not None and record["mode"]!=mode:continue
            rid=record["record_id"]
            if any(e["event"]=="completed" for e in by[rid]):continue
            if max_records_this_invocation is not None and processed>=max_records_this_invocation:break
            finished=_run_one(record,cases[record["case_id"]],permit,prepared,by[rid],journal,token_counter,transport,invocation_deadline)
            if finished is False:break
            processed+=1
    return {"run_id":run_id,"intended_records":len(records),"processed_this_invocation":processed,"outdir":str(outdir)}
