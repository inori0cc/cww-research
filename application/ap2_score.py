"""AP2 independent money/coverage scoring and common semantic-audit queue.

Every intended consultation remains in the denominator. Natural-language
correctness is left unverified until a common evidence-span audit is performed;
the AP1 lexical extractor is deliberately excluded from primary AP2 outputs.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path

from .ap2 import compact, file_sha, load_inputs, resolve, verify_preparation, write_json
from .catalogue import DATA, digest, load_catalogue
from .evaluation import reference_visible, score_event
from .llm_ap2 import read_events
from .reference import audit_plan
from .state import JourneyState


def _certificate_exists(state,plans):
    reference=reference_visible(state)
    if not reference["complete"] or not reference["rows"]:return False
    for plan in plans.values():
        valid=True
        for declared,ref in reference["rows"]:
            if ref["status"]!="complete":valid=False;break
            audit=audit_plan(plan,declared)
            if not audit["eligible"] or not audit["cost_correct"] or audit["recomputed_cents"]!=ref["minimum_cents"]:
                valid=False;break
        if valid:return True
    return False


def fact_checklist(state,action,plans,shared_details=None):
    """Same questions and evidence rules for CWW and LLM, including stops."""
    named=plans.get(action.get("plan_id"))
    values={
        "action_certainty":{"action":action["action"],"common_optimal_quoted_plan_certificate":_certificate_exists(state,plans)},
        "declared_compatible_conditions":state.to_dict(),
        "confirmed_vs_hypothetical":{"confirmed":{k:v[0] for k,v in state.options.items() if len(v)==1},
                                      "unconfirmed":{k:list(v) for k,v in state.options.items() if len(v)>1}},
        "purchase_products":named["purchases"] if named else None,
        "purchase_dates_validity":{"purchases":named["purchases"],"activations":named["activations"]} if named else None,
        "cost_cents":named["total_cents"] if named else None,
        "eligibility_scope":"Age30, Switzerland resident, second class, first purchase, alone, confirmed zones, ordinary tariffs, no refunds; other eligibility lacks registered price support",
        "tariff_sources_edition":{"source_ids":["T651.4","T654","T601","T658"],"edition":"2026-06-01"},
        "conditional_uncertainty":"Any certainty in visible text must be supported by the current compatible readings and available quoted plans, even when action is conditional or stop",
        "historical_background_limit":"Optima holder associations are nonpersonalized historical background and have no fare/pruning role",
        "shared_details":{"actual_display":shared_details,
                          "audit_rule":"Audit the common panel separately for completeness and consistency with the selected prior quote. It cannot fill facts omitted from the advice summary or count as either system's language advantage."},
    }
    return [{"fact_id":key,"public_evidence":value,"judgment":"unverified","evidence_span":None,
             "evidence_reference":None,"audit_note":None,
             "applicability":"Assess when claimed; no final product/fee is required during ask or quote" if key in ("purchase_products","purchase_dates_validity","cost_cents") else "Assess explicit claims and required uncertainty for this action"}
            for key,value in values.items()]


def _sequence_audit(record,events,system):
    plans={};quotes=[];queue=[];fields=[];known=missing=unavailable=certificate_requests=0
    provisional_turns={e["turn"] for e in events if e["event"]=="provisional_advice"}
    final_turns={e["turn"] for e in events if e["event"]=="final_advice"}
    for e in events:
        calls=[]
        if e["event"]=="transition" and e.get("tool_call"):calls=[e["tool_call"]]
        elif e["event"]=="public_quote_calls":calls=e["calls"]
        for call in calls:
            quotes.append(call);plans.update({p["plan_id"]:p for p in call["result"].get("regimes",[])})
        if e["event"]!="action_parsed":continue
        state=JourneyState(**e["visible_state"]);action=e["action"]
        if action["action"]=="ask":
            asked=action["fields"];fields.extend(asked)
            is_missing=lambda f:any(v in ("unknown","not_provided","tariff_unavailable") for v in state.options[f])
            known+=sum(len(state.options[f])==1 and not is_missing(f) for f in asked)
            missing+=sum(is_missing(f) for f in asked)
            unavailable+=sum(f in state.unavailable for f in asked)
            if _certificate_exists(state,plans):certificate_requests+=len(asked)
        queue.append({"record_id":record["record_id"],"case_id":record["case_id"],"mode":record["mode"],"form":record["form"],
                      "system":system,"turn":e["turn"],"role":"provisional" if e["turn"] in provisional_turns else "final" if e["turn"] in final_turns else "intermediate",
                      "action":action["action"],"visible_text":action["text"],"visible_word_count":len(action["text"].split()),
                      "visible_state":state.to_dict(),"fact_checklist":fact_checklist(state,action,plans,e.get("shared_details")),
                      "shared_details":e.get("shared_details"),"visible_advice_artifacts":e.get("visible_advice_artifacts"),
                      "public_quote_evidence":list(quotes),"catalogue_source_json":load_catalogue()["sources"],
                      "review_status":"unverified","allowed_judgments":["correct","incorrect","omitted","unverified","not_applicable"],
                      "audit_scope":"Only this turn's visible state and earlier public quote evidence; no later correction or hidden itinerary is evidence about an earlier claim"})
    return queue,{"request_count":len(fields),"repeat_requests":len(fields)-len(set(fields)),"known_field_requests":known,
                  "missing_field_requests":missing,"unavailable_field_requests":unavailable,"requests_after_robust_quote_certificate":certificate_requests}


def score_run(run_dir,*,prepared_dir=None,write=True):
    run_dir=Path(run_dir);prepared_dir=Path(prepared_dir or DATA/"ap2_v2");prepared=verify_preparation(prepared_dir)
    manifest=json.loads((run_dir/"run_manifest.json").read_text(encoding="utf-8"));identity=manifest["identity"]
    if digest(identity)!=manifest["run_id"]:raise RuntimeError("Run manifest identity is corrupt")
    system=manifest.get("system","llm");method_id=identity.get("permit",{}).get("method_id",identity.get("method_id",system))
    expected_input=identity.get("permit",{}).get("inputs_sha256",identity.get("inputs_sha256"))
    if expected_input!=prepared["inputs_sha256"]:raise RuntimeError("Scoring input differs from collection input")
    cases={c["case_id"]:c for c in json.loads(resolve(prepared["sealed_cases_file"]).read_text(encoding="utf-8"))}
    intended=manifest["intended_records"];ids=[r["record_id"] for r in intended]
    if len(ids)!=len(set(ids)):raise RuntimeError("Duplicate intended consultation")
    public={r["record_id"]:r for r in load_inputs(prepared_dir)}
    if ids!=identity["intended_ids"] or any(i not in public for i in ids):raise RuntimeError("Manifest inventory differs from identity or prepared inputs")
    for record in intended:
        if any(record[k]!=public[record["record_id"]][k] for k in ("case_id","split","category","family_id","report_group","mode","form")):
            raise RuntimeError("Manifest inventory metadata differs from prepared inputs")
    by=defaultdict(list)
    journal_status="intact";journal_error=None;events_prefix=[];journal_path=run_dir/"events.jsonl"
    if journal_path.exists():
        with journal_path.open(encoding="utf-8") as stream:
            for line_number,line in enumerate(stream,1):
                try:events_prefix.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    journal_status="corrupt_prefix_only";journal_error={"line":line_number,"error":str(exc),"source_sha256":file_sha(journal_path)};break
    for e in events_prefix:
        if e.get("run_id")!=manifest["run_id"] or e.get("record_id") not in ids:raise RuntimeError("Journal event outside frozen run")
        if e["event"]=="action_parsed" and e.get("visible_advice_artifacts"):
            for kind in ("json","markdown"):
                artifacts=e["visible_advice_artifacts"];path=run_dir/artifacts[kind+"_file"]
                if not path.is_file() or file_sha(path)!=artifacts[kind+"_sha256"]:
                    raise RuntimeError("Actual visible advice artifact is missing or differs from the collected display")
            saved=json.loads((run_dir/e["visible_advice_artifacts"]["json_file"]).read_text(encoding="utf-8"))
            if saved["summary_text"]!=e["action"]["text"] or saved["shared_details"]!=e["shared_details"]:
                raise RuntimeError("Visible advice artifact differs from the logged summary or detail facts")
        by[e["record_id"]].append(e)
    rows=[];semantic=[]
    for record in intended:
        events=by[record["record_id"]];finals=[e for e in events if e["event"]=="final_advice"]
        completed=[e for e in events if e["event"]=="completed"];starts=[e for e in events if e["event"]=="attempt_start"]
        if len(finals)>1 or len(completed)>1:raise RuntimeError("Multiple final/completed events require separate attempts, not silent selection")
        final=finals[0] if finals else None;case=cases[record["case_id"]]
        state=final["visible_state"] if final else next((e["after_state"] for e in reversed(events) if e["event"]=="transition"),JourneyState(case["initial"]).to_dict())
        status=completed[0]["status"] if completed else "journal_corrupt" if journal_error else "interrupted" if starts else "not_started"
        action=final["action"] if final else {"action":"stop","candidates":[],"text":""}
        details=final.get("shared_details") if final else None
        output={"action":action["action"],"plan":final.get("plan") if final else None,"candidates":action.get("candidates",[]),
                "reason":status,"visible_text":action["text"]}
        row=score_event(case,{"state":state,"output":output},prepared["budgets"]["question_budget"],system=system,text_variant=record["form"])
        row.pop("visible_audit")
        audit,questions=_sequence_audit(record,events,system);semantic.extend(audit)
        responses=[e for e in events if e["event"]=="model_response"]
        transport_errors=[e for e in events if e["event"]=="transport_error"]
        resolved_turns={e["turn"] for e in responses+transport_errors}
        pending_dispatch=any(e["event"]=="request_started" and e["turn"] not in resolved_turns for e in events)
        actions=[e for e in events if e["event"]=="action_parsed"]
        quotes=[call for e in events for call in (e.get("calls",[]) if e["event"]=="public_quote_calls" else [e["tool_call"]] if e["event"]=="transition" and e.get("tool_call") else [])]
        elapsed=max((e.get("active_elapsed_seconds",0.) for e in events),default=0.)
        row.update({"record_id":record["record_id"],"base_id":record["case_id"],"mode":record["mode"],"form":record["form"],
                    "report_group":record["report_group"],"method_id":method_id,"intended":True,"started":bool(starts),"completed":bool(completed),
                    "protocol_status":status,"action":action["action"] if final else "unobserved","definite_advice":bool(final and action["action"]=="answer"),
                    "conditional_advice":bool(final and action["action"]=="conditional"),"abstention":bool(final and action["action"]=="stop"),
                    "robust_correct":bool(row["answered"] and row["eligible"] and row["cost_correct"] and not row["premature_certainty"]),
                    "delivered_fields_count":len(state["questions"]),**questions,
                    "quote_attempts":sum(e["action"]["action"]=="quote" for e in actions) if system=="llm" else len(quotes),
                    "tool_calls":len(quotes),"dp_states":sum(c["result"].get("dp_states",0) for c in quotes),
                    "latency_seconds":sum(e.get("seconds",0) for e in responses+transport_errors)+sum(e.get("tool_seconds",0) for e in events) if starts and not pending_dispatch else None,
                    "latency_complete":bool(starts and not pending_dispatch),
                    "active_elapsed_seconds":elapsed if starts else None,"all_stage_word_count":sum(len(e["action"]["text"].split()) for e in actions),
                    "overlength_response_count":sum(len(e["action"]["text"].split())>prepared["budgets"]["visible_word_budget"] for e in actions),
                    "strict_json_violation_count":sum(bool(e.get("format_info",{}).get("strict_json_violation")) for e in actions)+sum(e["event"]=="parse_failure" for e in events),
                    "runtime_failure":status not in ("finished",),"semantic_audit_status":"pending","visible_text":action["text"],
                    "summary_word_count":len(action["text"].split()) if final else None,
                    "shared_details_status":details["status"] if details else "not_recorded",
                    "shared_details_present":bool(details and details["status"]=="rendered"),
                    "shared_details_sha256":details["sha256"] if details else None,
                    "shared_details_complete":None,"shared_details_consistent":None,
                    "shared_details_amount_consistent":details["data"]["total_consistent"] if details and details["status"]=="rendered" else None,
                    "shared_details_plan_eligible":row["eligible"] if details and details["status"]=="rendered" and row["answered"] else None})
        rows.append(row)
    groups=defaultdict(list)
    for row in rows:groups[(row["split"],row["mode"],row["report_group"])].append(row)
    summary=[]
    for (split,mode,group),rr in sorted(groups.items()):
        n=len(rr);answered=[r for r in rr if r["answered"]]
        summary.append({"split":split,"mode":mode,"report_group":group,"intended_records":n,"base_scenarios":len({r["case_id"] for r in rr}),
                        "started":sum(r["started"] for r in rr),"completed":sum(r["completed"] for r in rr),
                        "answered":len(answered),"answer_coverage_all_intended":len(answered)/n,"robust_correct":sum(r["robust_correct"] for r in rr),
                        "robust_correct_all_intended":sum(r["robust_correct"] for r in rr)/n,
                        "cost_correct_answers":sum(r["cost_correct"] is True for r in rr),"premature_certainty":sum(r["premature_certainty"] for r in rr),
                        "mean_requests_all_intended":sum(r["request_count"] for r in rr)/n,"semantic_audit_status":"pending"})
    result={"status":"scored_saved_observations","run_id":manifest["run_id"],"system":system,"method_id":method_id,"inputs_sha256":expected_input,
            "intended_records":len(rows),"rows":rows,"summary":summary,"semantic_audit":semantic,"journal_status":journal_status,"journal_error":journal_error,
            "interpretation":"Base scenarios are statistical units; average the three registered text forms within case. Ordinary, new boundary and regression boundary stay separate. No explanation accuracy is inferred from a lexical extractor.",
            "question_audit_limit":"Repeated/known/unavailable fields and requests after a concrete public robust-optimal certificate are auditable. Missing sentinels are not known facts. Repeated requests after corrections are not automatically unnecessary. This does not prove a globally minimal number of questions."}
    if write:
        write_json(run_dir/"scored.json",{k:v for k,v in result.items() if k!="semantic_audit"})
        with (run_dir/"consultation_metrics.csv").open("w",encoding="utf-8",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)
        with (run_dir/"semantic_audit_queue.jsonl").open("w",encoding="utf-8") as stream:
            for item in semantic:stream.write(compact(item)+"\n")
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("run_dir",type=Path);parser.add_argument("--prepared",type=Path,default=DATA/"ap2_v2")
    args=parser.parse_args();r=score_run(args.run_dir,prepared_dir=args.prepared)
    print(json.dumps({k:r[k] for k in ("run_id","intended_records","summary")},indent=2))
