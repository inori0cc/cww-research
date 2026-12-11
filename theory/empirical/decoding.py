"""Frozen, budget-aware decoders for the registered discrete CWW output.

No decoder runs inference or reads person records. The public phrase codebook
defines the only recoverable mixture coefficients (not estimated human meanings).
"""
from __future__ import annotations
import hashlib
import json
import re
from functools import lru_cache
import numpy as np

TASKS=("H","G")
NAMES={"H":"半价卡","G":"GA"}
STATUS_TEXT={"positive":"稳定为正", "negative":"稳定为负", "ambiguous":"存在相反读法",
             "insufficient":"证据不足", "unresolved":"范围核验未完成"}
ACTION_TEXT={"answer":"回答", "ask":"追问", "insufficient":"证据不足", "budget_end":"预算结束",
             "no_gain":"预计无收益，停止", "exhausted":"可问字段已用尽", "out_of_domain":"域外待核验", "continued":"继续咨询"}
FIELD_TEXT={"distance_day_median":"距离", "distance":"距离", "car_availability":"汽车可用性", "car":"汽车可用性",
            "price_attitude":"价格态度", "price":"价格态度", "schedule_attitude":"作息态度", "schedule":"作息态度",
            "transfer_attitude":"换乘态度", "transfer":"换乘态度"}
CODEBOOK_VERSION="cww-visible-1.1"


@lru_cache(maxsize=1)
def output_words():
    u=np.linspace(0,1,201,dtype=np.float64)
    result=np.array([np.maximum(1-2*u,0),np.maximum(1-np.abs(2*u-1),0),np.maximum(2*u-1,0)])
    result.flags.writeable=False
    return result


@lru_cache(maxsize=1)
def public_codebook():
    words=output_words(); labels=("偏低","中等","偏高")
    expressions={label:dict(weights=[float(i==j) for i in range(3)],Y=words[j].tolist()) for j,label in enumerate(labels)}
    for j in range(2):
        for lam in (.25,.5,.75):
            phrase=f"介于{labels[j]}与{labels[j+1]}之间"
            if lam!=.5: phrase+=f"（偏向{labels[j] if lam==.75 else labels[j+1]}）"
            weights=[0.,0.,0.]; weights[j]=lam; weights[j+1]=1-lam
            expressions[phrase]=dict(weights=weights,Y=(lam*words[j]+(1-lam)*words[j+1]).tolist())
    return dict(version=CODEBOOK_VERSION,grid=np.linspace(0,1,201).tolist(),expressions=expressions,
                statuses=STATUS_TEXT,actions=ACTION_TEXT,names=NAMES,
                notes="词句与权重为公开的操作定义；支持达标仅指N≥30、M≥15、有效量≥30。")


def _task(t):
    return {"half":"H","half_fare":"H","half_fare_card":"H","y_half":"H","H":"H","ga":"G","y_ga":"G","G":"G"}.get(t,t)


def normalize_snapshot(snapshot):
    """Accept the replay schema and the compact controlled-case schema."""
    s=dict(snapshot)
    s["statuses"]=list(s.get("statuses",s.get("status",["unresolved"]*2)))
    s["ranges"]=s.get("ranges",s.get("range",[[0,1],[0,1]]))
    s["scores"]=s.get("scores",s.get("score",[None,None]))
    s["candidates"]=[t for t in TASKS if t in {_task(x) for x in s.get("candidates",[])}]
    s["action"]=s.get("action","ask")
    if s["action"] not in ACTION_TEXT: raise ValueError(f"Unknown action: {s['action']}")
    s["evidence"]=s.get("evidence",[dict(N=0,M=0,n_eff=0)]*2)
    if "rule_ids" not in s:
        raw=s.get("rule_evidence",[[],[]])
        if isinstance(raw,dict): raw=[raw.get("half",[]),raw.get("ga",[])]
        s["rule_ids"]=[[str(r.get("rule_id",r.get("id",""))) if isinstance(r,dict) else str(r) for r in rs] for rs in raw] if len(raw)==2 else [[],[]]
    y=np.asarray(s["Y"],dtype=np.float64)
    if y.shape!=(2,201) or not np.all(np.isfinite(y)) or np.min(y)<0 or np.max(y)>1:
        raise ValueError("Y must be finite two by 201 membership arrays in [0,1]")
    s["Y"]=y
    return s


def supported(e):
    return e.get("N",0)>=30 and e.get("M",0)>=15 and e.get("n_eff",0)>=30


def canonical_hash(snapshot):
    return hashlib.sha256(json.dumps(snapshot,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=lambda x:x.tolist() if hasattr(x,"tolist") else str(x)).encode()).hexdigest()


def _phrase(y,decoder):
    candidates=list(public_codebook()["expressions"].items())
    if decoder in ("D1","D1-L1"): candidates=candidates[:3]
    losses=[]
    for phrase,entry in candidates:
        w=np.asarray(entry["Y"])
        loss=1-np.minimum(y,w).sum()/np.maximum(y,w).sum() if decoder=="D1" else np.mean(np.abs(y-w))
        losses.append(loss)
    return candidates[int(np.argmin(losses))][0]


def render(snapshot,decoder,character_budget):
    if decoder not in ("D1","D1-L1","D2","D3"): raise ValueError(decoder)
    s=normalize_snapshot(snapshot)
    candidate="、".join(NAMES[t] for t in s["candidates"]) or "无目标票"
    common=f"历史持票提示（非购买建议）。候选：{candidate}。动作：{ACTION_TEXT[s['action']]}。"
    if s["action"]=="ask" and s.get("next_question"):
        q=s["next_question"]; field=q.get("field") if isinstance(q,dict) else q
        common+=f"询问：{FIELD_TEXT.get(field,str(field))}。"
    result=dict(snapshot_hash=canonical_hash(snapshot),decoder=decoder,budget=character_budget,dictionary_version=CODEBOOK_VERSION,
                budget_infeasible=len(common)>character_budget,text="",length=0)
    if result["budget_infeasible"]: return result
    degree=[]; references=[]; statuses=[]; evidence=[]; widths=[]
    for p,t in enumerate(TASKS):
        name=NAMES[t]; y=s["Y"][p]; status=s["statuses"][p]
        if status not in STATUS_TEXT: raise ValueError(status)
        if y.max()>0: degree.append(f"{name}程度：{_phrase(y,decoder)}。")
        else: degree.append(f"{name}无可重构输出。")
        rank=0 if status in ("ambiguous","unresolved") else 1 if status=="insufficient" else 2
        statuses.append((rank,p,f"{name}状态：{STATUS_TEXT[status]}。"))
        e=s["evidence"][p]
        evidence.append(f"{name}支持：人数{int(e['N'])}，质量{float(e['M']):.2f}，有效量{float(e['n_eff']):.2f}。")
        lo,hi=s["ranges"][p]
        if lo is not None and hi is not None:
            widths.append(f"{name}范围：{'窄' if hi-lo<=.1+1e-12 else '宽'}。")
        ids=[str(v) for v in s["rule_ids"][p] if v]
        if ids:
            reference=re.sub(r"[^\w.\-]","_",ids[0])
            references.append(f"{name}规则：{reference}。")
    if decoder=="D3":
        sentences=[v[2] for v in sorted(statuses)]+degree+widths+evidence+references
    else: sentences=degree+references
    text=common
    for sentence in sentences:
        if len(text+sentence)<=character_budget: text+=sentence
    result.update(text=text,length=len(text))
    return result
