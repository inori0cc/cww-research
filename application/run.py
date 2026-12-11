"""Run all authorised application experiments without a model call."""
from __future__ import annotations
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
import csv
import gzip
import hashlib
import json
import platform
import sys
import time
from .catalogue import DATA, ROOT, RESULTS, verify_sources, dominance_checks, digest
from .cww import load_empirical_cards
from .replay import run_episode, checkpoint
from .evaluation import score_event, summarize, question_audit

BUDGETS = (0,1,2,4,6)


def verify_freeze():
    manifest = json.loads((DATA / "freeze.json").read_text(encoding="utf-8"))
    mismatches = [f for f, h in manifest["files"].items() if hashlib.sha256((ROOT/f).read_bytes()).hexdigest() != h]
    if mismatches:
        raise RuntimeError("Frozen input mismatch: " + ", ".join(mismatches))
    return manifest


def write_json(path, value):
    Path = type(ROOT)
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False)+"\n",encoding="utf-8")


def compact_episode(ep):
    ep = deepcopy(ep)
    for event in ep["events"]:
        a = event["output"]["assessment"]
        for row in a.get("rows", []):
            row["winner_plan_ids"] = [p["plan_id"] for p in row.pop("winners", [])]
    return ep


def run_all():
    started = time.perf_counter()
    freeze = verify_freeze()
    if not all(verify_sources().values()) or not all(x["holds"] for x in dominance_checks()):
        raise RuntimeError("Source or catalogue completeness check failed")
    cases = json.loads((DATA/"sealed_cases.json").read_text(encoding="utf-8"))
    public = {p["case_id"]:p for p in json.loads((DATA/"public_cases.json").read_text(encoding="utf-8"))}
    card_path = ROOT/"models/demo/rules.json"
    cards = load_empirical_cards(card_path)
    RESULTS.mkdir(parents=True,exist_ok=True)
    observation_path = RESULTS/"cww_observations.jsonl.gz"
    if observation_path.exists():
        raise RuntimeError("Raw observations already exist. Preserve the recorded run; use a separate output directory for a justified rerun.")
    rows, qa, runtimes, final_signatures = [], [], [], defaultdict(dict)
    with gzip.open(observation_path,"wt",encoding="utf-8") as raw:
        for variant in ("main","remove_empirical_rules","fixed_questions","first_reading","bare_decoder"):
            for case in cases:
                t = time.perf_counter()
                ep = run_episode(case,variant="main" if variant == "remove_empirical_rules" else variant,
                                 empirical_cards=[] if variant == "remove_empirical_rules" else cards)
                ep["variant"] = variant
                elapsed = time.perf_counter()-t
                raw.write(json.dumps(compact_episode(ep),ensure_ascii=False)+"\n")
                audit = question_audit(ep)
                qa.append({"case_id":case["case_id"],"split":case["split"],"category":case["category"],"variant":variant,**audit})
                runtimes.append({"case_id":case["case_id"],"variant":variant,"seconds":elapsed,"tool_operations":len(ep["tools"]),
                                 "dp_states":sum(x["result"].get("dp_states",0) for x in ep["tools"])})
                for budget in BUDGETS:
                    row = score_event(case,checkpoint(ep,budget),budget,variant=variant)
                    rows.append(row)
                last = ep["events"][-1]["output"]
                final_signatures[case["case_id"]][variant] = (last["action"],last.get("question"),last.get("plan",{}).get("plan_id") if last.get("plan") else None,
                                                           tuple(last["candidates"]))
            print(f"Completed {variant}: 72 semantic scenarios",flush=True)
    # Each form is really parsed and replayed. No shared hidden information enters the parser.
    text_rows, text_signatures = [], defaultdict(list)
    with gzip.open(RESULTS/"cww_text_observations.jsonl.gz","wt",encoding="utf-8") as raw:
        for case in cases:
            for variant in range(3):
                t = time.perf_counter()
                ep = run_episode(case,public[case["case_id"]],empirical_cards=cards,text_variant=variant)
                raw.write(json.dumps(compact_episode(ep),ensure_ascii=False)+"\n")
                for budget in BUDGETS:
                    text_rows.append(score_event(case,checkpoint(ep,budget),budget,text_variant=variant))
                last = ep["events"][-1]["output"]
                text_signatures[case["case_id"]].append((last["action"],last.get("question"),last["plan"]["plan_id"] if last.get("plan") else None))
    grouped = defaultdict(list)
    for row in rows:
        key=(row["split"],row["variant"],"boundary" if row["category"] == "boundary" else "ordinary",row["budget"])
        grouped[key].append(row)
    summaries = [{"split":k[0],"variant":k[1],"group":k[2],"budget":k[3],**summarize(v)} for k,v in grouped.items()]
    category = []
    for cat in sorted({c["category"] for c in cases}):
        group=[r for r in rows if r["split"] == "test" and r["variant"] == "main" and r["budget"] == 6 and r["category"] == cat]
        category.append({"category":cat,**summarize(group)})
    dependence = {v:{"changed_final_action_or_plan":sum(m["main"] != m[v] for m in final_signatures.values()),"base_scenarios":72}
                  for v in ("remove_empirical_rules","fixed_questions","first_reading","bare_decoder")}
    for v, rec in dependence.items():
        rec["request_count"] = sum(len(x["requested_fields"]) for x in qa if x["variant"] == v)
        rec["irrelevant_requests"] = sum(x["irrelevant_requests"] for x in qa if x["variant"] == v)
    composition = Counter(p for c in cases if c["split"] == "test" and c["category"] != "boundary" for p in c["reference"]["optimal_regimes"])
    execution = {"started_utc":datetime.now(timezone.utc).isoformat(),"elapsed_seconds":time.perf_counter()-started,
                 "python":sys.version,"platform":platform.platform(),"cpu":platform.processor(),"llm_status":"not_run_approval_required",
                 "llm_calls":0,"model_downloads":0,"freeze_hash":digest(freeze),
                 "code_sha256":{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/"application").glob("*.py"))},
                 "historical_cards":len(cards),"historical_card_sha256":hashlib.sha256(card_path.read_bytes()).hexdigest() if card_path.exists() else None,
                 "semantic_runs":360,"text_runs":216,"source_status":verify_sources(),
                 "paraphrase_consistent_base":sum(len(set(v)) == 1 for v in text_signatures.values()),"paraphrase_base":72,
                 "optimal_regime_counts_test_ordinary":dict(composition),"model_comparison_complete":False}
    for name,value in (("metrics.json",rows),("text_metrics.json",text_rows),("summary.json",summaries),("categories.json",category),
                       ("module_dependence.json",dependence),("question_audit.json",qa),("runtime.json",runtimes),("execution.json",execution)):
        write_json(RESULTS/name,value)
    with (RESULTS/"summary.csv").open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(summaries[0]));writer.writeheader();writer.writerows(summaries)
    print(json.dumps(execution,indent=2),flush=True)
    return execution


if __name__ == "__main__":
    run_all()
