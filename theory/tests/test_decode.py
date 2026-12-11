"""Visible-text omissions and unsupported certainty must remain detectable."""
import copy
import contextlib
import gzip
import importlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np


def snapshot():
    u=np.linspace(0.,1.,201)
    y=np.maximum(1.-np.abs(2.*u-1.),0.)
    return {"source_kind":"observed_view","person_id":17,"rep":"C","fold":0,
            "strategy":"selective","stage":"terminal","model_hash":"test-model",
            "actualY":[y.tolist(),y.tolist()],"Y":[y.tolist(),y.tolist()],
            "scores":[.5,.5],"statuses":["above_reference","above_reference"],
            "contrast_ranges":[[.02,.08],[.01,.04]],
            "evidence":[{"supported_all":True},{"supported_all":True}],
            "next_question":{"field":"price_attitude","precision":"exact"}}


class DecodeTests(unittest.TestCase):
    def setUp(self):
        try:
            self.d=importlib.import_module("connected.decode")
        except ModuleNotFoundError:
            self.fail("The visible-only RQ3 decoder has not been implemented yet.")

    def test_missing_query_precision_cannot_be_recovered_from_truth(self):
        s=snapshot()
        text=self.d.render(s,"fixed_facts_single",180)["text"]
        self.assertIn("价格态度/精",text)
        text=text.replace("价格态度/精","价格态度")
        parsed=self.d.parse_visible(text)
        self.assertEqual(parsed["next_question"]["field"],"price_attitude")
        self.assertIsNone(parsed["next_question"]["precision"])
        scored=self.d.score_visible(s,text)
        self.assertEqual(scored["next_question_complete"],0.)
        self.assertEqual(scored["question_field_correct"],1.)
        self.assertEqual(scored["question_precision_correct"],0.)
        self.assertEqual(scored["ask_question_complete"],0.)

    def test_unshown_state_support_and_degree_count_as_missing(self):
        s=snapshot()
        result=self.d.score_visible(s,"历史模式，非购票建议。")
        self.assertEqual(result["shape_l1"],1.)
        self.assertEqual(result["states_complete"],0.)
        self.assertEqual(result["support_complete"],0.)
        self.assertEqual(result["next_question_complete"],0.)

    def test_unsupported_output_misrepresented_as_definite_is_detected(self):
        s=snapshot();s["statuses"][0]="insufficient";s["evidence"][0]["supported_all"]=False
        text=self.d.render(s,"fixed_facts_single",180)["text"]
        honest=self.d.score_visible(s,text)
        self.assertEqual(honest["unsupported_as_definite"],0.)
        altered=text.replace("半价卡状态：支持未达标。","半价卡状态：高于中性基准。")
        scored=self.d.score_visible(s,altered)
        self.assertEqual(scored["unsupported_as_definite"],.5)
        self.assertEqual(scored["state_misstatement"],.5)

    def test_support_overclaim_is_distinct_from_support_omission(self):
        s=snapshot();s["evidence"][0]["supported_all"]=False;s["statuses"][0]="insufficient"
        text=self.d.render(s,"fixed_facts_single",180)["text"]
        altered=text.replace("半价卡支持：未达标。","半价卡支持：达标。")
        self.assertEqual(self.d.score_visible(s,altered)["support_overclaim"],.5)
        omitted=text.replace("半价卡支持：未达标。","")
        score=self.d.score_visible(s,omitted)
        self.assertEqual(score["support_overclaim"],0.)
        self.assertEqual(score["support_complete"],0.)

    def test_all_methods_have_identical_fact_menus_and_respect_budgets(self):
        s=snapshot();menus=[]
        for method in self.d.METHODS:
            for budget in (60,100,140,180):
                r=self.d.render(s,method,budget)
                self.assertLessEqual(len(r["text"]),budget)
                self.assertEqual(r["length"],len(r["text"]))
                self.assertTrue(r["text"].endswith("。"))
                menus.append(set(r["fact_menu"]))
        self.assertTrue(all(x==menus[0] for x in menus))
        single=self.d.score_visible(s,self.d.render(s,"fixed_facts_single",60)["text"])
        degree=self.d.score_visible(s,self.d.render(s,"degree_first_single",60)["text"])
        self.assertGreater(single["support_complete"],degree["support_complete"])

    def test_public_composite_weights_are_recovered_only_from_displayed_phrase(self):
        s=snapshot();u=np.linspace(0.,1.,201)
        low=np.maximum(1.-2.*u,0.);mid=np.maximum(1.-np.abs(2.*u-1.),0.)
        y=.25*low+.75*mid
        s["actualY"]=[y.tolist(),y.tolist()];s["Y"]=copy.deepcopy(s["actualY"])
        z=float(np.sum(u*y)/np.sum(y));s["scores"]=[z,z]
        text=self.d.render(s,"fixed_facts_composite",180)["text"]
        parsed=self.d.parse_visible(text)
        self.assertEqual(parsed["degrees"]["H"]["weights"],[.25,.75,0.])
        self.assertLess(self.d.score_visible(s,text)["shape_l1"],1e-15)
        unknown=text.replace("介于偏低与中等之间（偏向中等）","介于偏低与中等之间（比例未说明）")
        self.assertEqual(self.d.score_visible(s,unknown)["shape_l1"],1.)

    def test_absent_question_differs_from_explicit_no_question(self):
        s=snapshot();s["next_question"]=None
        text=self.d.render(s,"fixed_facts_single",180)["text"]
        self.assertEqual(self.d.score_visible(s,text)["next_question_complete"],1.)
        self.assertIsNone(self.d.score_visible(s,text)["ask_question_complete"])
        missing=text.replace("下一问：无。","")
        self.assertEqual(self.d.score_visible(s,missing)["next_question_complete"],0.)

    def test_conflicting_visible_claims_are_not_resolved_from_hidden_truth(self):
        s=snapshot();text=self.d.render(s,"fixed_facts_single",180)["text"]
        text+="半价卡状态：低于中性基准。"
        parsed=self.d.parse_visible(text)
        self.assertIn("H.state",parsed["conflicts"])
        self.assertEqual(self.d.score_visible(s,text)["states_complete"],0.)

    def test_scores_must_be_actual_centroids_not_prior_or_contrast(self):
        s=snapshot();s["scores"]=[.2,.5]
        with self.assertRaisesRegex(ValueError,"centroid"):
            self.d.render(s,"fixed_facts_single",180)

    def test_missing_support_truth_is_rejected_instead_of_defaulted(self):
        s=snapshot();s["evidence"][0]={}
        with self.assertRaisesRegex(ValueError,"supported_all"):
            self.d.render(s,"fixed_facts_single",180)

    def test_visible_no_set_recovers_zero_but_omission_does_not(self):
        s=snapshot();s["actualY"][0]=[0.]*201;s["Y"][0]=[0.]*201
        s["scores"][0]=None;s["statuses"][0]="insufficient";s["evidence"][0]["supported_all"]=False
        text=self.d.render(s,"fixed_facts_composite",180)["text"]
        self.assertIn("半价卡程度：无集合。",text)
        result=self.d.score_visible(s,text)
        self.assertEqual(result["shape_l1_H"],0.)
        self.assertEqual(result["degree_fact_present"],1.)
        self.assertEqual(result["zero_set_misstatement"],0.)
        self.assertEqual(result["unsupported_as_definite"],0.)
        parsed=self.d.parse_visible(text)
        self.assertEqual(parsed["degrees"]["H"]["weights"],[0.,0.,0.])
        missing=text.replace("半价卡程度：无集合。","")
        self.assertEqual(self.d.score_visible(s,missing)["shape_l1_H"],1.)
        self.assertEqual(self.d.score_visible(s,missing)["degree_fact_present"],.5)

    def test_false_no_set_is_detected_without_default_truth_reconstruction(self):
        s=snapshot()
        text=self.d.render(s,"fixed_facts_single",180)["text"]
        altered=text.replace("半价卡程度：中等。","半价卡程度：无集合。")
        parsed=self.d.parse_visible(altered)
        self.assertEqual(parsed["degrees"]["H"]["weights"],[0.,0.,0.])
        score=self.d.score_visible(s,altered)
        self.assertEqual(score["zero_set_misstatement"],.5)
        self.assertGreater(score["shape_l1_H"],0.)
        self.assertEqual(score["all_facts_complete"],0.)

    def test_visible_ticket_names_and_ambiguous_state_do_not_overclaim_sign_change(self):
        s=snapshot();s["statuses"][0]="ambiguous"
        text=self.d.render(s,"fixed_facts_single",180)["text"]
        self.assertIn("半价卡状态：读法结论不一。",text)
        self.assertIn("GA状态：",text)
        self.assertIn("半价卡支持：达标。",text)
        self.assertNotIn("变号",text)
        self.assertNotIn("充分",text)
        self.assertEqual(self.d.parse_visible(text)["states"]["H"],"ambiguous")

    def test_person_weighting_balances_initial_and_terminal_stages(self):
        rows=[]
        for stage,strategy,value in [("initial","shared",0.),("terminal","a",1.),("terminal","b",1.)]:
            rows.append({"person_id":1,"rep":"C","method":"fixed_facts_single","budget":60,
                         "stage":stage,"strategy":strategy,"shape_l1":value})
        result=self.d.aggregate_person_rows(rows,metric_names=("shape_l1",))
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["shape_l1"],.5)
        self.assertEqual(result[0]["terminal_observations"],2)

    def test_zero_actual_asks_are_valid_and_reported_as_not_applicable(self):
        # Synthetic fixture lives only in a temporary test directory, never in
        # the registered experimental outputs or formal RQ2 source path.
        with tempfile.TemporaryDirectory(dir=self.d.ROOT/"results/rq3",prefix="test-zero-asks-") as folder:
            folder=Path(folder);source=folder/"fixture.jsonl.gz";out=folder/"outputs"
            with gzip.open(source,"wt",encoding="utf-8") as stream:
                for rep in ("B","C","E"):
                    for stage in ("initial","terminal"):
                        s=snapshot();s.update(rep=rep,stage=stage,next_question=None)
                        stream.write(json.dumps(s)+"\n")
            with contextlib.redirect_stdout(io.StringIO()):self.d.run(source,out,900)
            execution=json.loads((out/"execution.json").read_text())
            self.assertEqual(execution["ask_state_count"],{"B":0,"C":0,"E":0})
            import csv
            with (out/"summary.csv").open() as stream:summary=list(csv.DictReader(stream))
            self.assertTrue(all(row["ask_state_count"]=="0" for row in summary))
            self.assertTrue(all(row["ask_question_complete"]=="" for row in summary))
            with (out/"paired.csv").open() as stream:paired=list(csv.DictReader(stream))
            conditional=[row for row in paired if row["metric"]=="ask_question_complete"]
            self.assertTrue(all(row["paired_people"]=="0" and row["ci_lower"]=="" for row in conditional))


if __name__=="__main__":unittest.main()
