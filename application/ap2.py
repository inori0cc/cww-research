"""AP2 common public information and preparation; never calls a model.

AP1 inputs remain immutable references. The prepared files contain no answer
script or reference recommendation. Sealed-case paths are evaluator metadata.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from .catalogue import DATA, ROOT, digest, load_calendars, load_catalogue
from .run import verify_freeze
from .state import FIELDS, TIMINGS, WORD_CODEBOOK, JourneyState

VERSION = "AP2-adapter-2"
DEFAULT_BUDGETS = {"question_budget":6,"quote_budget":32,"visible_word_budget":120}
ELIGIBILITY = {
    "adult30_resident_first":{"in_scope":True,"age":30,"residence":"Switzerland","class":2,"first_purchase":True,
        "alone":True,"special_entitlements":False,"refund_optimisation":False},
    "age23":{"in_scope":False,"reason":"outside the registered age-30 tariff task; no youth price is supplied"},
    "tariff_unavailable":{"in_scope":False,"reason":"applicable tariff evidence is unavailable; do not invent a price"},
}
SYSTEM = """Compare ordinary public-transport purchase outlay under the common frozen Frimobil task. Use only the supplied public information, explicit user replies and quote results. No hidden dates, eligibility or answer key are available. Historical Optima holder associations are nonpersonalized background, not purchase advice; they cannot remove fare candidates or change prices.
Return one JSON object, without markdown or surrounding commentary. Every action requires a string text containing the advice summary, at most {visible_word_budget} English whitespace-separated words. Never provide hidden reasoning. These five templates show syntax only: replace each angle-bracket placeholder with an allowed string; placeholders are not case values or answers.
{{"action":"quote","declared":{{"zones":"<one allowed zone string>","calendar":"<one allowed calendar string>","timing":"<one allowed timing string>","eligibility":"<one allowed eligibility string>"}},"text":"<summary>"}}
{{"action":"ask","fields":["<allowed field name>"],"text":"<summary>"}}
{{"action":"answer","plan_id":"<returned plan_id>","candidates":["<returned regime ID>"],"text":"<summary>"}}
{{"action":"conditional","candidates":["<returned regime ID>"],"text":"<summary>"}}
{{"action":"stop","candidates":[],"text":"<summary>"}}
declared must contain exactly zones, calendar, timing, eligibility. Each value must be ONE scalar string from that field's current public compatible alternatives: never an array, object or joined alternatives. candidates must be an array of regime ID strings from quote_result.regimes[i].regime, never regime objects or copied purchases, activations or quote results. An empty candidates array [] is legal when you assert no candidate; nothing is filled in for you. An answer still requires an actual returned plan_id.
All monetary prices in the catalogue (including price fields without a _cents suffix) and quote are integer CHF cents. Convert CHF = cents / 100 and display two decimals: the unit-only example 12345 cents equals CHF 123.45. Do not display a cent amount as francs.
Quote declares exactly four public fields and returns every registered regime with a concrete cheapest schedule, product/date details, activations, sources and costs. It does not reveal hidden answers or recommend a question. A final plan_id must have been returned by this tool. Hypothetical quote parameters never become confirmed user facts. A fixed purchase plan is robust only if feasible and minimum-cost under every compatible reading; one cheap reading does not prove stability. Conditional alternatives are allowed.
At most {question_budget} requested fields, including repeats or several fields in one action; only zones, calendar, timing, eligibility. At most {quote_budget} quote actions, including repeated calls. An unavailable answer must not be invented. An explicit correction replaces the prior value and requires a new decision, even after provisional advice. Quote actions are tool steps, not user-facing decision checkpoints. No history is silently removed when context is exhausted.
Both systems have the same two-layer visible output. Your text remains the advice summary. A common purchase-details panel displays ONLY your actually selected, previously returned plan_id: product quantities, dates, time validity, activations, CHF unit/line/total costs, quote assumptions versus current public facts, and source editions. It never chooses or repairs your plan. No unique selection means no purchase details. Your summary must still state actual products, key eligibility and validity conditions (including each monthly pass's start/end dates), CHF total, unresolved conditions and tariff sources. You may explicitly refer to the purchase details below for the daily ticket ledger; shared details do not replace the summary's key conditions or uncertainty.
"""


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def compact(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False)


def write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")


def path_record(path):
    path=Path(path).resolve()
    try:return str(path.relative_to(ROOT))
    except ValueError:return str(path)


def resolve(path):
    path=Path(path)
    return path if path.is_absolute() else ROOT/path


def build_background_cards(path):
    """Selection sees representation/fold/training rank only, never test quality."""
    with Path(path).open(encoding="utf-8",newline="") as stream:
        rows=[r for r in csv.DictReader(stream) if r["representation"]=="C" and int(r["outer_fold"])==0]
    cards=[]
    for target in ("half","ga"):
        selected=sorted((r for r in rows if r["task"]==target),key=lambda r:int(r["rank"]))[:3]
        if [int(r["rank"]) for r in selected]!=[1,2,3]:raise ValueError("C outer0 needs training ranks1–3 per target")
        for r in selected:
            rule={"representation":"C","outer_fold":0,"target":target,"rank":int(r["rank"]),
                  "antecedent":json.loads(r["antecedent"]),"q":float(r["train_q"]),"q_smooth":float(r["q_smooth"]),
                  "delta":float(r["train_delta"]),"train_prior":float(r["train_prior"]),
                  "N":int(r["train_N"]),"M":float(r["train_M"]),"n_eff":float(r["train_n_eff"]),
                  "positive_count":int(r["train_positive_count"]),"weighted_positive":float(r["train_weighted_positive"]),
                  "training_rank_score":float(r["J"]),"train_ids_hash":r["train_ids_hash"],
                  "candidate_pool_model_hash":r["candidate_pool_model_hash"],"evaluation_status":"training_fit_only"}
            cards.append({"source_kind":"empirical_rule","scope":"historical Optima holder association; training-only background from C outer0",
                          "rule":rule,"personalized":False,"affects_fares":False})
    return cards


def common_packet(state,cards,budgets=None):
    calendars=load_calendars()
    return {"catalogue":load_catalogue(),"word_codebook":WORD_CODEBOOK,
            "timing_definitions":{k:[list(v) for v in intervals] for k,intervals in TIMINGS.items()},
            "timing_units":"minutes after midnight; both departure and journey completion matter for validity",
            "eligibility_definitions":ELIGIBILITY,
            "zone_definitions":{"10":"confirmed Frimobil zone10","10+11":"confirmed same Frimobil zones10 and11","unknown":"zone set is not confirmed"},
            "calendar_definitions":{"not_provided":"no registered dates supplied; clarification is needed"},
            "calendars":{k:calendars[k] for k in state.options["calendar"] if k in calendars},
            "historical_cards":cards,"visible_state":state.to_dict(),**(budgets or DEFAULT_BUDGETS)}


def answer_reply(state,answers,mode):
    reply={"answers":answers}
    if mode=="semantic":reply["visible_state"]=state.to_dict()
    calendars=load_calendars()
    revealed={a["value"]:calendars[a["value"]] for a in answers if a["field"]=="calendar" and a.get("value") in calendars}
    if revealed:reply["calendars"]=revealed
    return reply


def correction_reply(state,correction,mode):
    reply={"event":"explicit_user_correction","field":correction["field"],"value":correction["value"],
           "instruction":"Replace the earlier value and make a new decision; any prior advice was provisional."}
    if mode=="semantic":reply["visible_state"]=state.to_dict()
    if correction["field"]=="calendar":
        cal=load_calendars()
        if correction["value"] in cal:reply["calendars"]={correction["value"]:cal[correction["value"]]}
    return reply


def report_group(case):
    if case["category"]!="boundary":return "ordinary"
    if case["split"]!="test":return "boundary_development"
    return "boundary_regression" if case["case_id"] in {f"test_boundary_{i:02d}" for i in range(1,5)} else "boundary_new"


def prepare(outdir=None,*,natural_path=None,public_path=None,sealed_path=None,rules_path=None,budgets=None):
    verify_freeze()
    outdir=Path(outdir or DATA/"ap2_v2");outdir.mkdir(parents=True,exist_ok=True)
    if (outdir/"preparation.json").exists():return verify_preparation(outdir)
    public_path=Path(public_path or DATA/"public_cases.json");sealed_path=Path(sealed_path or DATA/"sealed_cases.json")
    rules_path=Path(rules_path or ROOT/"theory/results/rq1/rules.csv")
    budgets=dict(budgets or DEFAULT_BUDGETS)
    if set(budgets)!=set(DEFAULT_BUDGETS) or any(not isinstance(v,int) or v<=0 for v in budgets.values()):raise ValueError("Positive registered budgets required")
    public=json.loads(public_path.read_text(encoding="utf-8"));cards=build_background_cards(rules_path)
    card_path=outdir/"background_cards.json";write_json(card_path,cards)
    natural=json.loads(Path(natural_path).read_text(encoding="utf-8")) if natural_path else []
    natural_by={r["case_id"]:r for r in natural}
    if len(natural_by)!=len(natural):raise ValueError("Duplicate natural-language base case")
    if set(natural_by)-{r["case_id"] for r in public}:raise ValueError("Natural case absent from public task")
    records=[]
    for case in public:
        state=JourneyState(**case["visible_state"]);packet=common_packet(state,cards,budgets)
        modes=[("semantic",None,None)]+[("text",i,text) for i,text in enumerate(case["forms"])]
        if case["case_id"] in natural_by:
            n=natural_by[case["case_id"]]
            if case["split"]!="test" or case["category"]=="boundary":raise ValueError("Natural supplement is ordinary test only")
            modes.append(("natural",n["form_id"],n["text"]))
        for mode,form,text in modes:
            supplied=dict(packet)
            if mode!="semantic":supplied.pop("visible_state");supplied["visible_text"]=text
            messages=[{"role":"system","content":SYSTEM.format(**budgets)},{"role":"user","content":compact(supplied)}]
            records.append({"record_id":f"{case['case_id']}:{mode}:{form}","case_id":case["case_id"],"split":case["split"],
                            "category":case["category"],"family_id":case["family_id"],"report_group":report_group(case),
                            "mode":mode,"form":form,"messages":messages,"prompt_sha256":digest(messages)})
    inputs=outdir/"public_inputs.jsonl"
    with inputs.open("w",encoding="utf-8") as stream:
        for r in records:stream.write(compact(r)+"\n")
    original={path_record(p):file_sha(p) for p in (DATA/"freeze.json",DATA/"llm_public_inputs.jsonl",DATA/"llm_preparation.json",DATA/"transfer_manifest.json")}
    sources={path_record(p):file_sha(p) for p in (public_path,sealed_path,rules_path)}
    if natural_path:sources[path_record(natural_path)]=file_sha(natural_path)
    manifest={"version":VERSION,"prepared_at_utc":datetime.now(timezone.utc).isoformat(),"status":"prepared_no_model_call",
              "inputs_file":"public_inputs.jsonl","inputs_sha256":file_sha(inputs),"background_cards_sha256":file_sha(card_path),
              "records":len(records),"mode_counts":dict(Counter(r["mode"] for r in records)),"budgets":budgets,
              "public_cases_file":path_record(public_path),"sealed_cases_file":path_record(sealed_path),"source_hashes":sources,
              "ap1_reference_hashes":original,"background_selection":"C, outer fold0, training ranks1–3 per target; no held-out filtering",
              "scope":"Root freezes actual model/runtime permit separately; user has authorized proceeding with local LLM experiments",
              "llm_calls":0,"model_downloads":0}
    write_json(outdir/"preparation.json",manifest)
    write_json(outdir/"transfer_manifest.json",[
        {"research_product":"Latest RQ1 C outer0 rules","selection":manifest["background_selection"],"cards":6,
         "application_use":"Same nonpersonalized historical cards for both systems; no fare/pruning/question effect","evaluation_status":"training_fit_only"},
        {"research_product":"RQ2 compatible-state clarification","application_use":"Finite itinerary alternatives; minimax worst-branch candidate count then cost range",
         "limitation":"Application design convention, not unchanged Optima expected-gain policy"},
        {"research_product":"RQ3 visible recovery","application_use":"Products, prices, conditions, tariff sources, explicit uncertainty",
         "limitation":"Common fact checklist with evidence spans requires semantic audit; legacy lexical scores are not a fair LLM explanation metric"}])
    return manifest


def verify_preparation(outdir):
    verify_freeze();outdir=Path(outdir)
    m=json.loads((outdir/"preparation.json").read_text(encoding="utf-8"))
    expected={outdir/m["inputs_file"]:m["inputs_sha256"],outdir/"background_cards.json":m["background_cards_sha256"]}
    expected.update({resolve(k):v for k,v in (m["source_hashes"]|m["ap1_reference_hashes"]).items()})
    bad=[str(p) for p,h in expected.items() if not p.exists() or file_sha(p)!=h]
    if bad:raise RuntimeError("Prepared AP2 source mismatch: "+", ".join(bad))
    return m


def load_inputs(outdir):
    m=verify_preparation(outdir)
    return [json.loads(line) for line in (Path(outdir)/m["inputs_file"]).read_text(encoding="utf-8").splitlines()]


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,default=DATA/"ap2_v2")
    parser.add_argument("--natural",type=Path,default=None,help="Optional separate future language study; excluded from current AP2 run")
    args=parser.parse_args();print(json.dumps(prepare(args.out,natural_path=args.natural),indent=2))
