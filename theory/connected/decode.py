"""Connected RQ3: fixed-order decoding and independent visible-text recovery.

Only actual Mamdani Y is reconstructed. Facts come from the same frozen snapshot
for all methods. Nothing omitted by the renderer is filled from evaluator truth.
"""
from __future__ import annotations

import argparse
from collections import defaultdict, Counter
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import time

import numpy as np

from empirical.decoding import public_codebook

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("fixed_facts_single", "fixed_facts_composite", "degree_first_single")
BUDGETS = (60, 100, 140, 180)
TASKS = ("H", "G")
TASK_LABELS = {"H": "半价卡", "G": "GA"}
SCOPE = "历史模式，非购票建议。"
STATUSES = {
    "above_reference": "高于中性基准", "below_reference": "低于中性基准",
    "at_reference": "等于中性基准", "ambiguous": "读法结论不一",
    "insufficient": "支持未达标", "out_of_domain": "域外",
}
DEFINITE = {"above_reference", "below_reference", "at_reference"}
FIELDS = {"distance_day_median": "距离", "car_availability": "汽车可用性",
          "price_attitude": "价格态度", "schedule_attitude": "作息态度", "transfer_attitude": "换乘态度"}
FIELD_ALIASES = {"distance": "distance_day_median", "car": "car_availability",
                 "price": "price_attitude", "schedule": "schedule_attitude", "transfer": "transfer_attitude"}
PRECISIONS = {"coarse": "粗", "exact": "精"}
WIDTH_THRESHOLD = .10
CODEBOOK = public_codebook()
EXPRESSIONS = CODEBOOK["expressions"]
PHRASES = tuple(EXPRESSIONS)
SHAPES = np.asarray([EXPRESSIONS[p]["Y"] for p in PHRASES], dtype=np.float64)
GRID = np.asarray(CODEBOOK["grid"], dtype=np.float64)
VERSION = "connected-visible-1.2"
METRICS = (
    "shape_l1", "shape_l1_H", "shape_l1_G", "degree_present", "degree_fact_present", "zero_set_misstatement", "scope_retained",
    "states_complete", "state_accuracy", "state_misstatement", "support_complete",
    "support_accuracy", "support_overclaim", "width_complete", "width_accuracy",
    "next_question_complete", "question_field_correct", "question_precision_correct",
    "ask_question_complete", "ask_question_field_correct", "ask_question_precision_correct",
    "state_support_next_complete", "all_facts_complete", "unsupported_as_definite",
    "ambiguous_as_definite", "out_of_domain_as_definite", "visible_characters",
)


def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()


def _file_hash(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024), b""):h.update(chunk)
    return h.hexdigest()


def _field(name):
    name=FIELD_ALIASES.get(name,name)
    if name not in FIELDS:raise ValueError(f"Unregistered next-question field: {name}")
    return name


def normalize_snapshot(snapshot):
    required=("person_id","rep","strategy","stage","scores","statuses","contrast_ranges","evidence","next_question")
    absent=[k for k in required if k not in snapshot]
    if absent:raise ValueError(f"Missing explicit snapshot facts: {absent}")
    if snapshot.get("source_kind") != "observed_view":raise ValueError("RQ3 requires new observed_view snapshots")
    if snapshot["rep"] not in ("B","C","E"):raise ValueError("Only frozen B/C/E representations are registered")
    actual=snapshot.get("actualY",snapshot.get("Y"))
    if actual is None:raise ValueError("Actual Mamdani Y is required")
    y=np.asarray(actual,dtype=np.float64)
    if y.shape!=(2,201) or not np.isfinite(y).all() or np.any(y<0) or np.any(y>1):
        raise ValueError("actualY must be finite2x201 membership values in[0,1]")
    if "actualY" in snapshot and "Y" in snapshot and not np.allclose(y,np.asarray(snapshot["Y"]),rtol=0,atol=1e-13):
        raise ValueError("Y alias differs from actualY")
    if len(snapshot["scores"])!=2:raise ValueError("Two actual centroids are required")
    for i in range(2):
        mass=float(y[i].sum());score=snapshot["scores"][i]
        if mass==0:
            if score is not None:raise ValueError("Zero actualY has no centroid; scores must be null, not a prior fallback")
        elif score is None or not np.isfinite(float(score)) or abs(float(score)-float((y[i]*GRID).sum()/mass))>1e-10:
            raise ValueError("scores must be the actualY centroid, not a contrast or prior score")
    statuses=tuple(snapshot["statuses"])
    if len(statuses)!=2 or any(s not in STATUSES for s in statuses):raise ValueError("Unknown contrast state")
    evidence=snapshot["evidence"]
    if isinstance(evidence,dict):
        support=evidence.get("supported_all")
        if not isinstance(support,(list,tuple)) or len(support)!=2:raise ValueError("evidence.supported_all must explicitly contain two booleans")
    else:
        if len(evidence)!=2 or any("supported_all" not in e for e in evidence):raise ValueError("Each target needs explicit supported_all")
        support=[e["supported_all"] for e in evidence]
    if any(not isinstance(v,(bool,np.bool_)) for v in support):raise ValueError("supported_all must be boolean")
    ranges=snapshot["contrast_ranges"]
    if len(ranges)!=2:raise ValueError("Two contrast ranges are required")
    widths=[]
    for interval in ranges:
        if interval is None or (len(interval)==2 and all(v is None for v in interval)):
            widths.append("unknown");continue
        if len(interval)!=2 or any(v is None for v in interval) or not np.isfinite(interval).all() or interval[0]>interval[1]:
            raise ValueError("Contrast range must have ordered finite endpoints or explicit nulls")
        widths.append("narrow" if float(interval[1])-float(interval[0])<=WIDTH_THRESHOLD else "wide")
    q=snapshot["next_question"]
    if q is not None:
        if not isinstance(q,dict) or "field" not in q or "precision" not in q:raise ValueError("Question truth needs field and explicit precision")
        if q["precision"] not in PRECISIONS:raise ValueError("Unknown query precision")
        q={"field":_field(q["field"]),"precision":q["precision"]}
    return {"original":snapshot,"Y":y,"statuses":statuses,"support":tuple(bool(x) for x in support),
            "widths":tuple(widths),"next_question":q,
            "losses":np.mean(np.abs(y[:,None,:]-SHAPES[None,:,:]),axis=2)}


def _facts(s,composite=False):
    facts={"scope":SCOPE}
    width_text={"narrow":"窄","wide":"宽","unknown":"未定"}
    for i,t in enumerate(TASKS):
        label=TASK_LABELS[t]
        facts[f"{t}.state"]=f"{label}状态：{STATUSES[s['statuses'][i]]}。"
        facts[f"{t}.support"]=f"{label}支持：{'达标' if s['support'][i] else '未达标'}。"
        facts[f"{t}.width"]=f"{label}差范围：{width_text[s['widths'][i]]}。"
        phrase="无集合" if s["Y"][i].sum()==0 else PHRASES[int(np.argmin(s["losses"][i,:9 if composite else 3]))]
        facts[f"{t}.degree"]=f"{label}程度：{phrase}。"
    q=s["next_question"]
    facts["next_question"]="下一问：无。" if q is None else f"下一问：{FIELDS[q['field']]}/{PRECISIONS[q['precision']]}。"
    return facts


def _render(s,method,budget):
    if method not in METHODS:raise ValueError(method)
    if budget not in BUDGETS:raise ValueError("Character budget must be60/100/140/180")
    facts=_facts(s,method=="fixed_facts_composite")
    fixed=("H.state","G.state","H.support","G.support","H.width","G.width","next_question")
    degree=("H.degree","G.degree")
    order=("scope",)+(degree+fixed if method=="degree_first_single" else fixed+degree)
    text="";shown=[];omitted=[]
    for key in order:
        if len(text)+len(facts[key])<=budget:
            text+=facts[key];shown.append(key)
        else:omitted.append(key)
    return {"method":method,"budget":budget,"text":text,"length":len(text),"fact_menu":list(facts),
            "fixed_order":list(order),"shown_facts":shown,"omitted_facts":omitted,"codebook_version":VERSION}


def render(snapshot,method,character_budget):
    return _render(normalize_snapshot(snapshot),method,character_budget)


def parse_visible(text):
    """Parse public clauses only. No snapshot, hidden weights or truth is accepted."""
    result={"scope":SCOPE in text,"states":{t:None for t in TASKS},"support":{t:None for t in TASKS},
            "widths":{t:None for t in TASKS},"degrees":{t:None for t in TASKS},
            "next_question":None,"conflicts":[],"unknown_clauses":[]}
    reverse_state={v:k for k,v in STATUSES.items()}
    reverse_field={v:k for k,v in FIELDS.items()}
    reverse_precision={v:k for k,v in PRECISIONS.items()}
    seen={}
    def assign(key,value,group=None,task=None):
        if key in seen and seen[key]!=value:
            if key not in result["conflicts"]:result["conflicts"].append(key)
            value=None
        if key in result["conflicts"]:value=None
        seen[key]=value
        if group is None:result[key]=value
        else:result[group][task]=value
    for clause in text.split("。"):
        if not clause or clause==SCOPE[:-1]:continue
        matched=False
        for t in TASKS:
            for label,group,semantic in (("状态","states","state"),("支持","support","support"),("差范围","widths","width"),("程度","degrees","degree")):
                prefix=f"{TASK_LABELS[t]}{label}："
                if not clause.startswith(prefix):continue
                raw=clause[len(prefix):]
                if semantic=="state":value=reverse_state.get(raw)
                elif semantic=="support":value={"达标":True,"未达标":False}.get(raw)
                elif semantic=="width":value={"窄":"narrow","宽":"wide","未定":"unknown"}.get(raw)
                else:
                    value=({"phrase":raw,"weights":list(EXPRESSIONS[raw]["weights"])} if raw in EXPRESSIONS else
                           {"phrase":"无集合","weights":[0.,0.,0.]} if raw=="无集合" else None)
                assign(f"{t}.{semantic}",value,group,t);matched=True
                if value is None:result["unknown_clauses"].append(clause)
        if clause.startswith("下一问："):
            raw=clause[len("下一问："):]
            if raw=="无":q={"field":None,"precision":None,"is_none":True}
            else:
                bits=raw.split("/")
                q={"field":reverse_field.get(bits[0]),"precision":reverse_precision.get(bits[1]) if len(bits)==2 else None,"is_none":False}
            assign("next_question",q);matched=True
        if not matched:result["unknown_clauses"].append(clause)
    return result


def _score(s,text,parsed=None):
    p=parse_visible(text) if parsed is None else parsed
    state_ok=[];support_ok=[];width_ok=[];l1=[];degree=[]
    state_mis=[];support_over=[];unsupported=[];ambiguous=[];domain=[];zero_mis=[]
    for i,t in enumerate(TASKS):
        state=p["states"][t];sup=p["support"][t];wid=p["widths"][t];deg=p["degrees"][t]
        state_ok.append(state is not None and state==s["statuses"][i])
        support_ok.append(sup is not None and sup==s["support"][i])
        width_ok.append(wid is not None and wid==s["widths"][i])
        present=deg is not None and deg["weights"] is not None
        degree.append(present)
        # All recovered coefficients come from the displayed public phrase.
        if present and deg["phrase"]=="无集合":
            l1.append(float(np.mean(np.abs(s["Y"][i]))))
        elif present:l1.append(float(s["losses"][i,PHRASES.index(deg["phrase"])]))
        else:l1.append(1.)
        zero_mis.append(present and (deg["phrase"]=="无集合")!=(float(s["Y"][i].sum())==0.))
        state_mis.append(state is not None and state!=s["statuses"][i])
        support_over.append(not s["support"][i] and sup is True)
        unsupported.append(not s["support"][i] and state in DEFINITE)
        ambiguous.append(s["statuses"][i]=="ambiguous" and state in DEFINITE)
        domain.append(s["statuses"][i]=="out_of_domain" and state in DEFINITE)
    q=s["next_question"];shown=p["next_question"]
    if q is None:
        field_ok=precision_ok=shown is not None and shown["is_none"]
    else:
        field_ok=shown is not None and not shown["is_none"] and shown["field"]==q["field"]
        precision_ok=shown is not None and not shown["is_none"] and shown["precision"]==q["precision"]
    next_ok=field_ok and precision_ok
    facts_ok=all(state_ok) and all(support_ok) and next_ok
    mean=lambda values:float(np.mean(values))
    return {"shape_l1":mean(l1),"shape_l1_H":l1[0],"shape_l1_G":l1[1],"degree_present":mean(degree),
            "degree_fact_present":mean(degree),"zero_set_misstatement":mean(zero_mis),
            "scope_retained":float(p["scope"]),"states_complete":float(all(state_ok)),"state_accuracy":mean(state_ok),
            "state_misstatement":mean(state_mis),"support_complete":float(all(support_ok)),"support_accuracy":mean(support_ok),
            "support_overclaim":mean(support_over),"width_complete":float(all(width_ok)),"width_accuracy":mean(width_ok),
            "next_question_complete":float(next_ok),"question_field_correct":float(field_ok),"question_precision_correct":float(precision_ok),
            "ask_question_complete":float(next_ok) if q is not None else None,
            "ask_question_field_correct":float(field_ok) if q is not None else None,
            "ask_question_precision_correct":float(precision_ok) if q is not None else None,
            "state_support_next_complete":float(facts_ok),
            "all_facts_complete":float(p["scope"] and facts_ok and all(width_ok) and all(degree) and not any(zero_mis)),
            "unsupported_as_definite":mean(unsupported),"ambiguous_as_definite":mean(ambiguous),
            "out_of_domain_as_definite":mean(domain),"visible_characters":float(len(text))}


def score_visible(snapshot,text):
    return _score(normalize_snapshot(snapshot),text)


def aggregate_person_rows(rows,metric_names=METRICS):
    """Average strategies within stage, then initial and terminal equally per person."""
    groups={}
    for row in rows:
        if row["stage"] not in ("initial","terminal"):continue
        key=(str(row["person_id"]),row["rep"],row["method"],int(row["budget"]))
        if key not in groups:groups[key]={"initial":[],"terminal":[],"strategies":set(),"ask_states":0}
        group=groups[key]
        group[row["stage"]].append(np.asarray([np.nan if row.get(m) is None else row[m] for m in metric_names],dtype=float))
        group["strategies"].add(row["strategy"])
        group["ask_states"]+=int(row.get("actual_ask",False))
    result=[]
    for key,group in sorted(groups.items()):
        if not group["initial"] or not group["terminal"]:raise ValueError(f"Person lacks initial or terminal observations: {key}")
        stage_means=[]
        for stage in ("initial","terminal"):
            values=np.asarray(group[stage]);counts=np.isfinite(values).sum(axis=0)
            stage_means.append(np.divide(np.nansum(values,axis=0),counts,out=np.full(len(metric_names),np.nan),where=counts>0))
        values=np.asarray(stage_means);counts=np.isfinite(values).sum(axis=0)
        person=np.divide(np.nansum(values,axis=0),counts,out=np.full(len(metric_names),np.nan),where=counts>0)
        record=dict(zip(("person_id","rep","method","budget"),key))
        record.update({m:None if np.isnan(v) else float(v) for m,v in zip(metric_names,person)})
        record.update(initial_observations=len(group["initial"]),terminal_observations=len(group["terminal"]),
                      strategy_count=len(group["strategies"]),ask_state_count=group["ask_states"])
        result.append(record)
    return result


def _write_json(path,value):
    Path(path).write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")


def _write_csv(path,rows):
    if not rows:raise ValueError("No result rows")
    with Path(path).open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]));writer.writeheader();writer.writerows(rows)


def protocol():
    return {"version":VERSION,"methods":list(METHODS),"character_budgets":list(BUDGETS),
            "scope_phrase":SCOPE,"visible_task_labels":TASK_LABELS,"status_phrases":STATUSES,
            "support_phrases":{"达标":True,"未达标":False},
            "degree_dictionary_source":"empirical.decoding.public_codebook expressions only",
            "degree_words":3,"single_plus_composite_words":9,"degree_choice":"Minimum L1 on actualY, same criterion for both candidate menus; original dictionary order breaks ties",
            "fact_order":["scope","H.state","G.state","H.support","G.support","H.width","G.width","next_question","H.degree","G.degree"],
            "degree_first_order":["scope","H.degree","G.degree","H.state","G.state","H.support","G.support","H.width","G.width","next_question"],
            "packing":"One fixed pass in order: add a complete clause if it fits; otherwise omit it and continue. No truncation or adaptive optimisation.",
            "fact_menu":"Identical for every method; only degree candidate vocabulary or fixed order differs",
            "width_threshold":WIDTH_THRESHOLD,"range_definition":"actual centroid minus matched-activation neutral-prior consequent centroid; width of the compatible contrast range",
            "missing_degree_l1":1.,"zero_actualY":"Visible no-set recovers the zero set with weights[0,0,0] and L1=0 for true zero Y; omission remains L1=1; explicit false no-set is separately detected; centroid must be null",
            "recovery":"Independent parser reads only displayed text and public dictionary; missing facts fail; no default precision, state, support or coefficients",
            "person_weighting":"Within person/representation/method/budget average strategies within each stage, then initial and terminal equally; conditionally defined ask-only metrics exclude non-ask states before stage means",
            "primary_pairs":[["fixed_facts_composite","fixed_facts_single"],["degree_first_single","fixed_facts_single"]],
            "bootstrap":{"replicates":2000,"seed":20261211,"unit":"person","confidence":.95,"interpretation":"Conditional on frozen models and observations"},
            "case_selection":"First3 person IDs in sorted frozen input order for each representation; no outcome-based selection",
            "required_ask_reporting":"Source ask-state count and ask-person count; field+coarse/exact recovery on actual asks separately from explicit no-question recovery",
            "zero_ask_denominator":"A valid observation, reported as zero source ask states and undefined (CSV blank/JSON null) conditional ask recovery and paired intervals; no data substitution or outcome requirement",
            "llm_calls":0,"model_downloads":0}


def prepare(outdir):
    outdir=Path(outdir);outdir.mkdir(parents=True,exist_ok=True)
    p=protocol();target=outdir/"protocol.json"
    if target.exists():
        if json.loads(target.read_text(encoding="utf-8"))!=p:raise RuntimeError("Frozen RQ3 protocol differs; do not silently retune")
    else:_write_json(target,p)
    book={"version":VERSION,"shape_source_version":CODEBOOK["version"],"grid":CODEBOOK["grid"],"expressions":EXPRESSIONS,
          "states":STATUSES,"tasks":TASK_LABELS,"fields":FIELDS,"precisions":PRECISIONS,"scope":SCOPE,
          "support":{"达标":True,"未达标":False},"range_width":{"窄":"narrow","宽":"wide","未定":"unknown"},
          "empty_set":{"visible_phrase":"无集合","weights":[0.,0.,0.],"meaning":"Explicit zero membership set, distinct from omitted degree fact; outside the 3+6 nonempty degree vocabulary"},
          "notes":"Operational public meanings, not measured human interpretations; no displayed numeric range endpoints are implied."}
    _write_json(outdir/"public_codebook.json",book)
    return p


def _paired(person,rep,budget,rng,replicates=2000):
    selected=[r for r in person if r["rep"]==rep and r["budget"]==budget]
    by={method:{r["person_id"]:r for r in selected if r["method"]==method} for method in METHODS}
    ids=sorted(by[METHODS[0]])
    if any(set(by[m])!=set(ids) for m in METHODS):raise ValueError("Methods do not share the same people")
    n=len(ids)
    counts=rng.multinomial(n,np.full(n,1/n),size=replicates).astype(np.float64)
    comparisons=[]
    for a,b in (("fixed_facts_composite","fixed_facts_single"),("degree_first_single","fixed_facts_single")):
        av=np.asarray([[np.nan if by[a][i][m] is None else by[a][i][m] for m in METRICS] for i in ids])
        bv=np.asarray([[np.nan if by[b][i][m] is None else by[b][i][m] for m in METRICS] for i in ids])
        diff=av-bv;mask=np.isfinite(diff);den=counts@mask.astype(float)
        draws=np.divide(counts@np.nan_to_num(diff),den,out=np.full(den.shape,np.nan),where=den>0)
        for j,m in enumerate(METRICS):
            observed=diff[mask[:,j],j];valid=draws[np.isfinite(draws[:,j]),j]
            bounds=np.quantile(valid,[.025,.975]) if len(valid) else [None,None]
            comparisons.append({"rep":rep,"budget":budget,"method_a":a,"method_b":b,"metric":m,"paired_people":len(observed),
                                "mean_a_minus_b":float(observed.mean()) if len(observed) else None,
                                "ci_lower":None if bounds[0] is None else float(bounds[0]),"ci_upper":None if bounds[1] is None else float(bounds[1]),
                                "bootstrap_replicates":replicates})
    return comparisons


def run(input_path,outdir,max_seconds=900):
    start=time.monotonic();started_at=datetime.now(timezone.utc).isoformat();outdir=Path(outdir);p=prepare(outdir)
    input_path=Path(input_path)
    if not input_path.exists():raise FileNotFoundError("Formal RQ2 snapshots are not available; no synthetic replacement is allowed")
    if (outdir/"execution.json").exists() or (outdir/"visible_outputs.jsonl.gz").exists():
        raise FileExistsError("RQ3 observations already exist; do not overwrite the frozen run")
    # Read only identifiers/roles for fixed case selection and strict source inventory.
    source_counts=Counter();ask_counts=Counter({r:0 for r in ("B","C","E")});person_ids=defaultdict(set);seen=set();line_count=0
    with gzip.open(input_path,"rt",encoding="utf-8") as f:
        for line_count,line in enumerate(f,1):
            row=json.loads(line)
            if row["stage"] not in ("initial","terminal"):continue
            key=(str(row["person_id"]),row["rep"],row["strategy"],row["stage"])
            if key in seen:raise ValueError(f"Duplicate person/strategy/stage snapshot: {key}")
            seen.add(key);person_ids[row["rep"]].add(str(row["person_id"]))
            source_counts[(row["rep"],row["stage"])]+=1
            if row["next_question"] is not None:ask_counts[row["rep"]]+=1
    if set(person_ids)!={"B","C","E"}:raise ValueError("Formal input must contain all B/C/E representations")
    example_ids={r:set(sorted(ids,key=lambda x:(int(x) if x.isdigit() else x))[:3]) for r,ids in person_ids.items()}
    count_rendered=0;examples=[]
    temp=outdir/"visible_outputs.jsonl.gz.inprogress"
    def records():
        nonlocal count_rendered
        with gzip.open(input_path,"rt",encoding="utf-8") as source,gzip.open(temp,"wt",encoding="utf-8") as target:
            for line_number,line in enumerate(source,1):
                snapshot=json.loads(line)
                if snapshot["stage"] not in ("initial","terminal"):continue
                if time.monotonic()-start>max_seconds:raise TimeoutError("Registered900-second run limit exceeded; no completed result claimed")
                s=normalize_snapshot(snapshot);snapshot_hash=_hash(snapshot)
                for method in METHODS:
                    for budget in BUDGETS:
                        displayed=_render(s,method,budget);parsed=parse_visible(displayed["text"])
                        metrics=_score(s,displayed["text"],parsed)
                        record={"source_line":line_number,"snapshot_sha256":snapshot_hash,"person_id":snapshot["person_id"],
                                "rep":snapshot["rep"],"strategy":snapshot["strategy"],"stage":snapshot["stage"],
                                "actual_ask":s["next_question"] is not None,**displayed,"parsed_visible":parsed,"metrics":metrics}
                        target.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+"\n");count_rendered+=1
                        if str(snapshot["person_id"]) in example_ids[snapshot["rep"]] and method in ("fixed_facts_single","fixed_facts_composite","degree_first_single") and budget in (60,180):
                            examples.append(record)
                        yield {k:record[k] for k in ("person_id","rep","strategy","stage","actual_ask","method","budget")} | metrics
    people=aggregate_person_rows(records())
    temp.replace(outdir/"visible_outputs.jsonl.gz")
    _write_csv(outdir/"person_metrics.csv",people)
    summaries=[]
    for rep in ("B","C","E"):
        for method in METHODS:
            for budget in BUDGETS:
                rows=[r for r in people if r["rep"]==rep and r["method"]==method and r["budget"]==budget]
                record={"rep":rep,"method":method,"budget":budget,"people":len(rows),
                        "source_state_count":sum(source_counts[(rep,stage)] for stage in ("initial","terminal")),
                        "ask_state_count":ask_counts[rep],"ask_people":sum(r["ask_state_count"]>0 for r in rows)}
                for m in METRICS:
                    values=[r[m] for r in rows if r[m] is not None]
                    record[m]=float(np.mean(values)) if values else None
                summaries.append(record)
    _write_csv(outdir/"summary.csv",summaries)
    rng=np.random.default_rng(20261211);paired=[]
    for rep in ("B","C","E"):
        for budget in BUDGETS:
            if time.monotonic()-start>max_seconds:raise TimeoutError("Registered900-second run limit exceeded during paired analysis")
            paired.extend(_paired(people,rep,budget,rng))
    _write_csv(outdir/"paired.csv",paired)
    with gzip.open(outdir/"fixed_id_cases.jsonl.gz","wt",encoding="utf-8") as f:
        for record in examples:f.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+"\n")
    _write_json(outdir/"execution.json",{"status":"completed_non_llm","started_at_utc":started_at,
        "completed_at_utc":datetime.now(timezone.utc).isoformat(),
        "elapsed_seconds":time.monotonic()-start,"max_seconds":max_seconds,"input_file":str(input_path),"input_sha256":_file_hash(input_path),
        "input_lines":line_count,"primary_snapshots":sum(source_counts.values()),"rendered_texts":count_rendered,
        "people_per_rep":{r:len(v) for r,v in person_ids.items()},"ask_state_count":dict(ask_counts),
        "stage_counts":{f"{r}:{s}":v for (r,s),v in source_counts.items()},"fixed_example_ids":{r:sorted(v) for r,v in example_ids.items()},
        "person_metric_rows":len(people),"protocol_sha256":_hash(p),"code_sha256":_file_hash(__file__),
        "output_sha256":{x.name:_file_hash(x) for x in outdir.iterdir() if x.is_file() and x.name!="execution.json"},
        "llm_calls":0,"model_downloads":0,"interpretation":"Person-paired reconstruction of frozen actualY and visible facts; no human comprehension or purchasing claim."})
    print(json.dumps({"snapshots":sum(source_counts.values()),"renders":count_rendered,"ask_states":dict(ask_counts),"seconds":time.monotonic()-start},indent=2))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--input",type=Path,default=ROOT/"results/rq2/primary_snapshots.jsonl.gz")
    parser.add_argument("--out",type=Path,default=ROOT/"results/rq3")
    parser.add_argument("--prepare",action="store_true")
    parser.add_argument("--max-seconds",type=int,default=900)
    args=parser.parse_args()
    if not 1<=args.max_seconds<=900:parser.error("Single-run limit must be1–900seconds")
    if args.prepare:prepare(args.out);print("Prepared frozen RQ3 protocol; no snapshots or models executed.")
    else:run(args.input,args.out,args.max_seconds)
