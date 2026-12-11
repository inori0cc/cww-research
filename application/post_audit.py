"""Summarise saved observations without rerunning or retuning the advisor."""
from collections import defaultdict
import csv
import gzip
import json
from .catalogue import RESULTS, ROOT, DATA
from .evaluation import summarize
from .run import verify_freeze, write_json


def main():
    verify_freeze()
    rows=json.loads((RESULTS/"metrics.json").read_text(encoding="utf-8"))
    groups=defaultdict(list)
    for r in rows:
        if r["split"]=="test" and r["budget"]==6:
            groups[(r["variant"],r["family_id"])].append(r)
    family=[{"variant":k[0],"family_id":k[1],**summarize(v)} for k,v in groups.items()]
    write_json(RESULTS/"family_metrics.json",family)
    trace=[]
    with gzip.open(RESULTS/"cww_observations.jsonl.gz","rt",encoding="utf-8") as f:
        for line in f:
            ep=json.loads(line)
            for event in ep["events"]:
                out=event["output"]
                trace.append({"case_id":ep["case_id"],"variant":ep["variant"],"step":event["step"],
                              "state_id":out["state_id"],"action":out["action"],"request_count":event["request_count"],
                              "question":out["question"],"status":out["assessment"]["status"],"stop_reason":out["reason"],
                              "concrete_plan":out["plan"],"visible_text":out["visible_text"],
                              "empirical_use":"background_only","fee_selection":"public_tariff_quote_minimum",
                              "following_user_event":event.get("following_user_event"),"script_answer":event.get("answer")})
    write_json(RESULTS/"decision_evidence.json",trace)
    qa=json.loads((RESULTS/"question_audit.json").read_text(encoding="utf-8"))
    diagnostics={}
    for v in ("main","remove_empirical_rules","fixed_questions","first_reading","bare_decoder"):
        selected=[r for r in rows if r["split"]=="test" and r["category"]!="boundary" and r["budget"]==6 and r["variant"]==v]
        asks=[q for q in qa if q["split"]=="test" and q["category"]!="boundary" and q["variant"]==v]
        diagnostics[v]={**summarize(selected),"total_requests":sum(len(x["requested_fields"]) for x in asks),
                        "irrelevant_requests":sum(x["irrelevant_requests"] for x in asks),
                        "template_families":len({x["family_id"] for x in selected})}
    write_json(RESULTS/"test_diagnostics.json",diagnostics)
    write_json(DATA/"transfer_manifest.json",[
        {"research_product":"RQ1 holder rules","input_scope":"Historical Optima fields and two holder labels",
         "application_change":"Loaded as background; no individual matching to journey fields",
         "location":"application.cww.load_empirical_cards","observed_use":"24 cards loaded; no candidate pruning or monetary effect",
         "metric":"remove_empirical_rules changes0/72 final actions/plans","limitation":"Not evidence that empirical holder rules improve purchase recommendations"},
        {"research_product":"RQ2 compatible representations and selective clarification","input_scope":"Survey-field ambiguity and model stability",
         "application_change":"Finite itinerary alternatives; exact declared-input quotes; minimax worst-branch candidate count then cost range",
         "location":"application.cww.CWWAdvisor.assess/choose_question","observed_use":"27 versus39 requests on40 ordinary test cases",
         "metric":"coverage, premature certainty, requests","limitation":"Application design convention, not unchanged survey expected-gain policy; no human effort measured"},
        {"research_product":"RQ3 state-preserving explanation","input_scope":"Frozen CWW inference and visible recoverability",
         "application_change":"Concrete products, cost, applicability and tariff edition; no common fuzzy-shape target for an LLM",
         "location":"application.cww.render_advice; application.evaluation.visible_audit","observed_use":"40/40 ordinary test final explanations retain registered provenance; bare decoder0/40",
         "metric":"explicit public claims and omissions","limitation":"Finite lexical audit does not establish human comprehension; LLM natural-language claims require supported semantic review"},
    ])
    print(json.dumps(diagnostics,indent=2))


if __name__=="__main__":main()
