"""Score genuine saved model advice; absence of observations stays not_run.

Cost/eligibility use the same independent evaluator. Free-form evidence whose
wording is outside the finite public extractor is marked for review, not false.
"""
import argparse
import json
from pathlib import Path
from .catalogue import DATA, RESULTS
from .evaluation import score_event, summarize
from .run import write_json, verify_freeze


def score(path):
    verify_freeze()
    p=Path(path)
    if not p.exists():
        return {"status":"not_run","observations":0,"reason":"No genuine model observation file exists"}
    records=[json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()]
    cases={x["case_id"]:x for x in json.loads((DATA/"sealed_cases.json").read_text(encoding="utf-8"))}
    finals=[r for r in records if r["event"]=="final_advice"]
    completed=[r for r in records if r["event"]=="completed"]
    rows=[]
    for r in finals:
        case_id,mode,form=r["record_id"].split(":")
        action=r["action"]
        output={"action":action["action"],"plan":r.get("plan"),"candidates":action.get("candidates",[]),
                "reason":r["status"],"visible_text":action["text"]}
        event={"state":r["visible_state"],"output":output}
        row=score_event(cases[case_id],event,6,system="llm",text_variant=None if form=="None" else int(form))
        row["protocol_status"]=r["status"]
        row["evidence_audit_status"]="finite_extractor_only; review unrecognized natural-language claims before comparing explanation accuracy"
        row["visible_text"]=action["text"]
        rows.append(row)
    # A failure remains in the coverage denominator. It is not silently dropped.
    final_ids={r["record_id"] for r in finals}
    failures=[r for r in completed if r["record_id"] not in final_ids]
    summaries=[]
    for group in ("ordinary","boundary"):
        selected=[r for r in rows if (r["category"]=="boundary")== (group=="boundary")]
        failure_n=sum((cases[r["record_id"].split(":")[0]]["category"]=="boundary")== (group=="boundary") for r in failures)
        summary=summarize(selected)
        denominator=len(selected)+failure_n
        summary.update({"group":group,"attempted_records":denominator,"runtime_or_protocol_failures_without_advice":failure_n,
                        "answer_coverage_all_attempted":summary["answered"]/denominator if denominator else None})
        summaries.append(summary)
    result={"status":"scored_real_observations","rows":rows,"summary":summaries,"failure_records":failures,
            "unit_warning":"Aggregate textual variants within base case before paired statistical comparison; semantic and text modes remain separate.",
            "explanation_warning":"An unrecognized natural-language claim is unverified, not automatically false. Use the same price/qualification/source truth for both systems."}
    write_json(RESULTS/(p.stem+"_scored.json"),result)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("path")
    print(json.dumps(score(parser.parse_args().path),indent=2))
