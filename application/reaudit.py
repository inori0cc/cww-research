"""Re-score frozen saved consultations after an evaluator correction.

Never replays an advisor or edits source scenarios. Preserve raw observation
hashes and record differences from the previous numerical metrics explicitly.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime, timezone
import csv
import gzip
import hashlib
import json
from .catalogue import DATA, RESULTS, ROOT, digest
from .evaluation import score_event, summarize
from .reference import audit_plan
from .replay import checkpoint
from .run import BUDGETS, verify_freeze, write_json


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def scenario_overlap(cases):
    content = lambda c: {k:v for k,v in c.items() if k not in ("case_id","split")}
    dev = defaultdict(list)
    for c in cases:
        if c["split"] == "dev":
            dev[digest(content(c))].append(c["case_id"])
    matches = {}
    for c in cases:
        if c["split"] == "test" and digest(content(c)) in dev:
            matches[c["case_id"]] = dev[digest(content(c))]
    ordinary = [c for c in cases if c["split"] == "test" and c["category"] != "boundary"]
    boundary = [c for c in cases if c["split"] == "test" and c["category"] == "boundary"]
    report = {"duplicate_definition":"All frozen fields except case_id and split are identical; includes hidden itinerary, initial state, answers, corrections and reference.",
              "exact_test_dev_matches":matches,
              "ordinary_test_records":len(ordinary),
              "ordinary_exact_dev_repeats":sum(c["case_id"] in matches for c in ordinary),
              "ordinary_template_families":len({c["family_id"] for c in ordinary}),
              "ordinary_shared_dev_template_families":len({c["family_id"] for c in ordinary}&{c["family_id"] for c in cases if c["split"]=="dev"}),
              "boundary_test_records":len(boundary),
              "boundary_regression_retests":sum(c["case_id"] in matches for c in boundary),
              "boundary_new_vs_dev_inputs":sum(c["case_id"] not in matches for c in boundary),
              "interpretation":"Boundary test01–04 are regression retests, not unseen cases. The8 boundary results cannot be reported as8 unseen examples. Ordinary40 contain no exact dev duplicates but share20 template families."}
    return report, matches


def _read_episodes(path):
    with gzip.open(path,"rt",encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def main():
    freeze = verify_freeze()
    prior_correction = (json.loads((RESULTS/"corrections.json").read_text(encoding="utf-8"))
                        if (RESULTS/"corrections.json").exists() else {})
    cases_list = json.loads((DATA/"sealed_cases.json").read_text(encoding="utf-8"))
    cases = {c["case_id"]:c for c in cases_list}
    overlap, repeats = scenario_overlap(cases_list)
    write_json(RESULTS/"scenario_overlap_audit.json", overlap)
    raw_paths = [RESULTS/"cww_observations.jsonl.gz", RESULTS/"cww_text_observations.jsonl.gz"]
    raw_before = {p.name:file_hash(p) for p in raw_paths}
    numerical_differences, source_result_hashes, regenerated = {}, {}, {}
    invoice_count, invalid_invoices, memo = 0, [], {}
    for path, output in zip(raw_paths,("metrics.json","text_metrics.json")):
        previous = json.loads((RESULTS/output).read_text(encoding="utf-8"))
        source_result_hashes[output] = file_hash(RESULTS/output)
        rows = []
        for ep in _read_episodes(path):
            c = cases[ep["case_id"]]
            for call in ep["tools"]:
                for plan in call["result"].get("regimes",[]):
                    invoice_count += 1
                    key=digest({"declared":call["parameters"],"plan":plan})
                    if key not in memo:
                        memo[key] = audit_plan(plan,call["parameters"])
                    invoice=memo[key]
                    if not invoice["eligible"] or not invoice["cost_correct"]:
                        invalid_invoices.append({"case_id":ep["case_id"],"variant":ep["variant"],"plan_id":plan["plan_id"],"audit":invoice})
            for budget in BUDGETS:
                row = score_event(c,checkpoint(ep,budget),budget,variant=ep["variant"],text_variant=ep["text_variant"])
                row["input_novelty"] = ("development" if c["split"]=="dev" else
                                        "boundary_regression_retest" if c["case_id"] in repeats else
                                        "new_boundary_input" if c["category"]=="boundary" else
                                        "new_ordinary_input_shared_template_family")
                rows.append(row)
        if len(rows) != len(previous):
            raise AssertionError("Re-audit changed the observation denominator")
        changed=[]
        for old,new in zip(previous,rows):
            a={k:v for k,v in old.items() if k!="input_novelty"}
            b={k:v for k,v in new.items() if k!="input_novelty"}
            if a != b:
                changed.append({"case_id":new["case_id"],"variant":new["variant"],"budget":new["budget"],
                                "changed_fields":{k:{"before":a.get(k),"after":b.get(k)} for k in set(a)|set(b) if a.get(k)!=b.get(k)}})
        numerical_differences[output] = changed
        write_json(RESULTS/output,rows)
        regenerated[output] = rows
    rows=regenerated["metrics.json"]
    grouped=defaultdict(list)
    for row in rows:
        grouped[(row["split"],row["variant"],"boundary" if row["category"]=="boundary" else "ordinary",row["budget"])].append(row)
    summaries=[]
    for k,v in grouped.items():
        summaries.append({"split":k[0],"variant":k[1],"group":k[2],"budget":k[3],**summarize(v),
                          "exact_dev_regression_retests":sum(r["input_novelty"]=="boundary_regression_retest" for r in v),
                          "new_vs_dev_inputs":sum(r["input_novelty"].startswith("new_") for r in v) if k[0]=="test" else None})
    write_json(RESULTS/"summary.json",summaries)
    with (RESULTS/"summary.csv").open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(summaries[0]));writer.writeheader();writer.writerows(summaries)
    categories=[]
    for cat in sorted({c["category"] for c in cases_list}):
        v=[r for r in rows if r["split"]=="test" and r["variant"]=="main" and r["budget"]==6 and r["category"]==cat]
        categories.append({"category":cat,**summarize(v),
                           "exact_dev_regression_retests":sum(r["input_novelty"]=="boundary_regression_retest" for r in v),
                           "new_vs_dev_inputs":sum(r["input_novelty"].startswith("new_") for r in v)})
    write_json(RESULTS/"categories.json",categories)
    from .post_audit import main as post_audit
    post_audit()
    raw_after={p.name:file_hash(p) for p in raw_paths}
    assert raw_before==raw_after,"Raw advisor observations must not change"
    assert verify_freeze()==freeze,"Frozen scenarios must not change"
    execution=json.loads((RESULTS/"execution.json").read_text(encoding="utf-8"))
    execution["scenario_overlap_audit"]=overlap
    execution["latest_evaluator_correction"]="half_fare_validity_2026-12-10"
    execution["original_collection_code_hashes_retained"]=True
    write_json(RESULTS/"execution.json",execution)
    ordinary=[r for r in rows if r["split"]=="test" and r["category"]!="boundary" and r["variant"]=="main" and r["budget"]==6]
    report={"correction_id":"half_fare_validity_2026-12-10","at_utc":datetime.now(timezone.utc).isoformat(),
            "bug":"An expired, not-yet-valid, or partially covering Half Fare card was accepted merely because a card existed in the purchase plan.",
            "fix":"Every reduced ticket requires a card covering its validity dates; a reduced ticket cannot cover a journey on a date without a valid Half Fare card.",
            "regression_before":"3 invalid-card cases failed;1 valid-card control passed; see half_fare_regression_red.txt",
            "advisor_rerun":False,"frozen_inputs_changed":False,"llm_calls":0,"model_downloads":0,
            "raw_observation_sha256":raw_after,"prior_metric_sha256":source_result_hashes,
            "original_prior_metric_sha256":prior_correction.get("original_prior_metric_sha256", prior_correction.get("prior_metric_sha256", source_result_hashes)),
            "numerical_metric_changes":numerical_differences,"quoted_plan_invoices_reaudited":invoice_count,
            "unique_quoted_invoices":len(memo),"invalid_quoted_invoices":invalid_invoices,
            "ordinary40_result":summarize(ordinary),"scenario_overlap":overlap,
            "corrected_evaluator_sha256":file_hash(ROOT/"application/reference.py"),
            "derived_result_sha256":{p.name:file_hash(p) for p in sorted(RESULTS.iterdir()) if p.is_file() and p.suffix in (".json",".csv") and p.name not in ("corrections.json","verification.json")}}
    write_json(RESULTS/"corrections.json",report)
    print(json.dumps({"changed_numeric_rows":{k:len(v) for k,v in numerical_differences.items()},
                      "invoices_reaudited":invoice_count,"invalid_invoices":len(invalid_invoices),
                      "ordinary40_cost_correct":report["ordinary40_result"]["cost_correct_answers"],
                      "boundary_regression_retests":overlap["boundary_regression_retests"]},indent=2))


if __name__=="__main__":main()
