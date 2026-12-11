"""AP2 public-information and durable-collection checks; no real model calls."""
import importlib
import json
import platform
from pathlib import Path

import pytest

from application.catalogue import DATA, ROOT
from application.state import JourneyState


def module(name="application.ap2"):
    try:
        return importlib.import_module(name)
    except ModuleNotFoundError:
        pytest.fail(f"Required AP2 implementation is absent: {name}")


def first_public():
    return json.loads((DATA/"public_cases.json").read_text())[0]


def test_background_cards_select_training_rank_without_test_statistics():
    ap=module();cards=ap.build_background_cards(ROOT/"theory/results/rq1/rules.csv")
    assert [(c["rule"]["target"],c["rule"]["rank"]) for c in cards]==[
        ("half",1),("half",2),("half",3),("ga",1),("ga",2),("ga",3)]
    assert all(c["rule"]["representation"]=="C" and c["rule"]["outer_fold"]==0 for c in cards)
    assert all(not c["personalized"] and not c["affects_fares"] for c in cards)
    assert all(not any(k.startswith("test_") or k in ("effective_summary","direction_reproduced") for k in c["rule"]) for c in cards)


def test_common_public_packet_supplies_timing_semantics_and_no_answer_store():
    ap=module();state=JourneyState(**first_public()["visible_state"])
    packet=ap.common_packet(state,[])
    assert packet["timing_definitions"]["edge_return"]==[[480,500],[540,560]]
    assert packet["eligibility_definitions"]["adult30_resident_first"]["age"]==30
    assert packet["eligibility_definitions"]["age23"]["in_scope"] is False
    assert set(packet["calendars"])==set(state.options["calendar"])
    assert not (set(packet)&{"hidden","reference","selected_question","optimal_regimes"})


def test_prepare_preserves_final_inputs_and_registered_modes(tmp_path):
    ap=module();before=(DATA/"freeze.json").read_bytes();old_prompt=(DATA/"ap2_v2/public_inputs.jsonl").read_bytes()
    manifest=ap.prepare(tmp_path)
    records=ap.load_inputs(tmp_path)
    assert len(records)==288
    assert (tmp_path/"public_inputs.jsonl").read_bytes()==old_prompt
    assert manifest["mode_counts"]=={"semantic":72,"text":216}
    assert not any("natural_forms" in p for p in manifest["source_hashes"])
    r=next(x for x in records if x["mode"]=="text")
    supplied=json.loads(r["messages"][1]["content"])
    assert "visible_text" in supplied and "visible_state" not in supplied
    assert "source_visible_state_sha256" not in supplied
    assert "authorship" not in supplied
    assert (DATA/"freeze.json").read_bytes()==before
    assert (DATA/"ap2_v2/public_inputs.jsonl").read_bytes()==old_prompt
    assert ap.verify_preparation(tmp_path)["inputs_sha256"]==manifest["inputs_sha256"]


def test_text_answer_reply_does_not_reveal_unrequested_semantic_state():
    ap=module();state=JourneyState(**first_public()["visible_state"])
    answers=[{"field":"timing","value":"single","provenance":"scripted_user_answer"}]
    reply=ap.answer_reply(state,answers,mode="text")
    assert reply=={"answers":answers}
    assert "visible_state" in ap.answer_reply(state,answers,mode="semantic")


def make_permit(tmp_path,records=1,**settings):
    ap=module();prepared=tmp_path/"prepared";m=ap.prepare(prepared)
    selected=[r for r in ap.load_inputs(prepared) if r["split"]=="dev" and r["mode"]=="semantic"][:records]
    runtime=tmp_path/"runtime_fixture.py";runtime.write_text("# Isolated runtime identity fixture; never executed.\n")
    permit={"scope":"application_AP2","phase":"pilot","method_id":"local-qwen-test-fixture",
            "authorization":{"authorized":True,"source":"user_explicit_instruction","reference":"User authorized continuation of local LLM comparison"},
            "identity_verified_by":"agent","model_id":"local-model","model_revision":"fixture-revision",
            "model_file_sha256":"a"*64,"tokenizer_sha256":"b"*64,"chat_template_sha256":"c"*64,
            "backend":"direct_local_mlx","inputs_sha256":m["inputs_sha256"],
            "runtime_files_sha256":{str(runtime):ap.file_sha(runtime)},"runtime_dependencies":{"python":platform.python_version()},
            "intended_ids":[r["record_id"] for r in selected],"temperature":0,"seed":20261210,
            "max_new_tokens":512,"context_window_tokens":32768,"max_generations":48,
            "generation_timeout_seconds":180,"case_timeout_seconds":1800,**settings}
    path=tmp_path/"permit.json";ap.write_json(path,permit)
    return path,prepared,selected


def response(action):
    return {"id":"fixture-response","object":"chat.completion","choices":[{"index":0,"message":{"role":"assistant","content":json.dumps(action)},"finish_reason":"stop"}],
            "usage":{"prompt_tokens":123,"completion_tokens":20,"total_tokens":143}}


def stop_action():return {"action":"stop","candidates":[],"text":"I cannot establish a robust purchase plan from these declared conditions."}


def test_fixed_json_adapter_accepts_one_fence_but_records_format_violation():
    llm=module("application.llm_ap2")
    action,format_info=llm.parse_action("```json\n"+json.dumps(stop_action())+"\n```")
    assert action==stop_action() and format_info["strict_json_violation"] is True
    with pytest.raises(ValueError):llm.parse_action(json.dumps(stop_action())+json.dumps(stop_action()))
    with pytest.raises(ValueError):llm.parse_action('{"action":"stop","action":"answer","candidates":[],"text":"x"}')
    with pytest.raises(ValueError):llm.parse_action('{"action":"stop","text":"x"}')


def test_configurable_budget_and_exact_raw_request_are_retained(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,ids=make_permit(tmp_path,max_new_tokens=1024)
    out=tmp_path/"observations"
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda messages:123,transport=lambda permit,messages:response(stop_action()))
    events=llm.read_events(out/"events.jsonl")
    request=next(r for r in events if r["event"]=="request_started")
    assert request["request"]["max_tokens"]==1024
    assert request["request"]["messages"]==ids[0]["messages"]
    assert any(r["event"]=="attempt_start" for r in events)
    assert any(r["event"]=="model_response" and "fixture-response" in r["raw"] for r in events)
    assert events[-1]["status"]=="finished"


def test_context_overflow_is_a_recorded_attempt_without_model_dispatch(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path)
    def forbidden(*args):raise AssertionError("No model dispatch is permitted after context overflow")
    out=tmp_path/"observations"
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda messages:32700,transport=forbidden)
    events=llm.read_events(out/"events.jsonl")
    assert events[-1]["status"]=="context_limit"
    assert not any(r["event"]=="request_started" for r in events)
    assert any(r["event"]=="context_stop" and r["input_tokens"]==32700 for r in events)


def test_resume_uses_stored_answers_without_repeating_successful_generation(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path)
    out=tmp_path/"observations";count=[0]
    def interrupted_counter(messages):
        count[0]+=1
        if count[0]==2:raise KeyboardInterrupt("injected process interruption before next request")
        return 123
    ask={"action":"ask","fields":["timing"],"text":"Please confirm timing."}
    with pytest.raises(KeyboardInterrupt):
        llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=interrupted_counter,transport=lambda p,m:response(ask))
    def finish(p,m):
        assert json.loads(m[-1]["content"])["answers"][0]["field"]=="timing"
        return response(stop_action())
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=finish)
    events=llm.read_events(out/"events.jsonl")
    assert len([r for r in events if r["event"]=="model_response"])==2
    final=next(r for r in events if r["event"]=="final_advice")
    assert final["visible_state"]["questions"]==["timing"]


def test_run_identity_mismatch_cannot_reuse_completed_record_ids(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path)
    out=tmp_path/"observations"
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(stop_action()))
    p=json.loads(permit.read_text());p["max_new_tokens"]=1024;permit.write_text(json.dumps(p))
    with pytest.raises(RuntimeError,match="identity"):
        llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(stop_action()))


def test_unknown_dispatched_outcome_is_not_automatically_regenerated(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path)
    out=tmp_path/"observations"
    def interrupted(*args):raise KeyboardInterrupt("crash after dispatch")
    with pytest.raises(KeyboardInterrupt):llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=interrupted)
    def forbidden(*args):raise AssertionError("Unknown dispatched request must not be repeated")
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=forbidden)
    assert llm.read_events(out/"events.jsonl")[-1]["status"]=="interrupted_unknown_outcome"


def test_batch_limit_keeps_full_intended_denominator_and_is_resumable(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,selected=make_permit(tmp_path,records=2)
    out=tmp_path/"observations"
    result=llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(stop_action()),
                       split="dev",mode="semantic",limit=1,max_seconds=900)
    manifest=json.loads((out/"run_manifest.json").read_text())
    assert len(manifest["intended_records"])==2 and result["processed_this_invocation"]==1
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(stop_action()),limit=1,max_seconds=900)
    assert len([r for r in llm.read_events(out/"events.jsonl") if r["event"]=="completed"])==2


def test_batch_deadline_pauses_before_dispatch_without_losing_case(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path)
    out=tmp_path/"observations"
    def forbidden(*args):raise AssertionError("Batch has no room for the registered generation deadline")
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=forbidden,max_seconds=.01)
    events=llm.read_events(out/"events.jsonl")
    assert any(e["event"]=="batch_pause" for e in events)
    assert not any(e["event"]=="completed" for e in events)
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(stop_action()))
    assert llm.read_events(out/"events.jsonl")[-1]["status"]=="finished"


def test_quote_steps_do_not_trigger_correction_and_answer_is_provisional():
    llm=module("application.llm_ap2");ap=module()
    cases=json.loads((DATA/"sealed_cases.json").read_text())
    case=next(c for c in cases if c.get("correction"))
    record={"mode":"semantic","messages":[]}
    session=llm.Consultation(record,case,ap.DEFAULT_BUDGETS)
    declared={f:v[0] for f,v in case["initial"].items()}
    quoted=session.apply({"action":"quote","declared":declared,"text":"Check these declared conditions."})
    assert quoted["corrected"] is False and quoted["decisions"]==0
    plan=quoted["reply"]["quote_result"]["regimes"][0]
    after=session.apply({"action":"answer","plan_id":plan["plan_id"],"candidates":[plan["regime"]],"text":"Provisional purchase advice."})
    assert after["kind"]=="transition" and after["provisional_advice"] is not None
    assert after["reply"]["event"]=="explicit_user_correction"
    assert after["after_state"]["options"][case["correction"]["field"]]==[case["correction"]["value"]]


def test_backend_file_change_prevents_dispatch_under_stale_identity(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path)
    (tmp_path/"runtime_fixture.py").write_text("# Changed implementation\n")
    with pytest.raises(RuntimeError,match="runtime"):
        llm.collect(permit,prepared_dir=prepared,outdir=tmp_path/"observations",token_counter=lambda m:123,transport=lambda p,m:response(stop_action()))


def test_scoring_keeps_unstarted_and_interrupted_intended_records(tmp_path):
    llm=module("application.llm_ap2");scorer=module("application.ap2_score")
    permit,prepared,_=make_permit(tmp_path,records=2);out=tmp_path/"observations"
    def interrupted(*args):raise KeyboardInterrupt("injected process loss")
    with pytest.raises(KeyboardInterrupt):
        llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=interrupted)
    result=scorer.score_run(out,prepared_dir=prepared)
    assert len(result["rows"])==2
    assert {r["protocol_status"] for r in result["rows"]}=={"interrupted","not_started"}
    assert result["summary"][0]["intended_records"]==2
    assert result["summary"][0]["answer_coverage_all_intended"]==0.


def test_stop_text_is_in_common_semantic_audit_not_lexically_marked_wrong(tmp_path):
    llm=module("application.llm_ap2");scorer=module("application.ap2_score")
    permit,prepared,_=make_permit(tmp_path);out=tmp_path/"observations"
    action={"action":"stop","candidates":[],"text":"Definitely purchase the annual pass; it is always cheapest."}
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(action))
    result=scorer.score_run(out,prepared_dir=prepared)
    queue=result["semantic_audit"]
    assert queue and queue[0]["visible_text"]==action["text"]
    uncertainty=next(f for f in queue[0]["fact_checklist"] if f["fact_id"]=="conditional_uncertainty")
    assert uncertainty["judgment"]=="unverified" and uncertainty["evidence_span"] is None
    assert "visible_audit" not in result["rows"][0]


def test_correction_does_not_erase_already_shown_field_requests():
    llm=module("application.llm_ap2");ap=module()
    case=next(c for c in json.loads((DATA/"sealed_cases.json").read_text()) if c.get("correction"))
    session=llm.Consultation({"mode":"semantic","messages":[]},case,ap.DEFAULT_BUDGETS)
    changed=session.apply({"action":"ask","fields":["calendar"]*6,"text":"Please confirm the calendar."})
    assert changed["corrected"] is True and changed["request_attempts"]==6
    exhausted=session.apply({"action":"ask","fields":["zones"],"text":"Please confirm zones."})
    assert exhausted["status"]=="question_budget_exhausted" and exhausted["request_attempts"]==7


def test_final_recovery_restores_attempt_counts_before_completed(tmp_path):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path);out=tmp_path/"observations"
    ask={"action":"ask","fields":["timing"]*7,"text":"Please confirm timing."}
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(ask))
    events=llm.read_events(out/"events.jsonl")
    assert events[-1]["request_attempts"]==7
    # Isolated crash fixture: final_advice was durable but completed was not.
    (out/"events.jsonl").write_text("\n".join(json.dumps(e) for e in events[:-1])+"\n")
    def forbidden(*args):raise AssertionError("Saved final advice must not be regenerated")
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=forbidden)
    assert llm.read_events(out/"events.jsonl")[-1]["request_attempts"]==7


@pytest.mark.parametrize("timeout_location",["finish_reason","local_execution"])
def test_backend_timeout_keeps_partial_raw_without_accepting_it(tmp_path,timeout_location):
    llm=module("application.llm_ap2");permit,prepared,_=make_permit(tmp_path);out=tmp_path/"observations"
    partial=response(stop_action())
    if timeout_location=="finish_reason":partial["choices"][0]["finish_reason"]="timeout"
    else:partial["local_execution"]={"timed_out":True}
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:partial)
    events=llm.read_events(out/"events.jsonl")
    assert any(e["event"]=="model_response" for e in events)
    assert not any(e["event"]=="final_advice" for e in events)
    assert events[-1]["status"]=="generation_timeout"


def test_newly_revealed_calendar_carries_dates_without_other_state():
    ap=module();state=JourneyState(**first_public()["visible_state"])
    answer={"field":"calendar","value":"dense_5_o2","provenance":"scripted_user_answer"}
    reply=ap.answer_reply(state,[answer],mode="text")
    assert "visible_state" not in reply
    assert list(reply["calendars"])==["dense_5_o2"]
    assert reply["calendars"]["dense_5_o2"]["dates"]==["2026-06-03","2026-06-04","2026-06-05","2026-06-06","2026-06-07"]


def test_scorer_rejects_changed_inventory_despite_intact_identity(tmp_path):
    llm=module("application.llm_ap2");scorer=module("application.ap2_score")
    permit,prepared,_=make_permit(tmp_path,records=2);out=tmp_path/"observations"
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(stop_action()),limit=1)
    path=out/"run_manifest.json";manifest=json.loads(path.read_text());manifest["intended_records"].pop();path.write_text(json.dumps(manifest))
    with pytest.raises(RuntimeError,match="inventory"):
        scorer.score_run(out,prepared_dir=prepared)


def test_missing_sentinels_are_not_known_field_requests():
    scorer=module("application.ap2_score")
    state=JourneyState({"zones":["unknown"],"calendar":["not_provided"],"timing":["single"],"eligibility":["adult30_resident_first"]})
    record={"record_id":"fixture","case_id":"fixture","mode":"semantic","form":None}
    event={"event":"action_parsed","turn":0,"visible_state":state.to_dict(),
           "action":{"action":"ask","fields":["zones","calendar"],"text":"Please confirm the missing area and dates."}}
    _,metrics=scorer._sequence_audit(record,[event],"llm")
    assert metrics["known_field_requests"]==0
    assert metrics["missing_field_requests"]==2


def test_corrupt_journal_tail_retains_all_intended_denominators(tmp_path):
    llm=module("application.llm_ap2");scorer=module("application.ap2_score")
    permit,prepared,_=make_permit(tmp_path,records=2);out=tmp_path/"observations"
    llm.collect(permit,prepared_dir=prepared,outdir=out,token_counter=lambda m:123,transport=lambda p,m:response(stop_action()),limit=1)
    path=out/"events.jsonl"
    with path.open("a") as f:f.write('{"event":"request_st')
    original=path.read_bytes();result=scorer.score_run(out,prepared_dir=prepared)
    assert result["intended_records"]==2 and result["journal_status"]=="corrupt_prefix_only"
    assert path.read_bytes()==original


def test_matched_cww_run_uses_same_intended_inventory_and_independent_scorer(tmp_path):
    runner=module("application.ap2_cww");ap=module();scorer=module("application.ap2_score")
    prepared=tmp_path/"prepared";ap.prepare(prepared);out=tmp_path/"cww"
    runner.run_cww(prepared_dir=prepared,outdir=out,split="dev",mode="semantic",limit=1)
    scored=scorer.score_run(out,prepared_dir=prepared)
    assert scored["intended_records"]==288
    observed=[r for r in scored["rows"] if r["completed"]]
    assert len(observed)==1 and observed[0]["system"]=="cww"
    assert observed[0]["robust_correct"] is True
    assert scored["semantic_audit"] and scored["semantic_audit"][0]["public_quote_evidence"]
