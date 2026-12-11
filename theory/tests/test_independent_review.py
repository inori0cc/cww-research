"""Independent RQ1 artifact audit; no training or parameter selection is rerun."""
from dataclasses import replace
from pathlib import Path
import hashlib
import json
import pickle
import unittest
import numpy as np
import pandas as pd
from empirical.data import load_dataset

ROOT=Path(__file__).resolve().parents[1]
FEATURES=('distance_day_median','car_availability','price_attitude','schedule_attitude','transfer_attitude')
TASKS=('half','ga')
REPS=('B','C','E')


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def hats(x,c):
    x=np.asarray(x);out=np.zeros((len(x),len(c)))
    for j in range(len(c)):
        if j==0:out[:,j]=np.clip((c[1]-x)/(c[1]-c[0]),0,1)
        elif j==len(c)-1:out[:,j]=np.clip((x-c[-2])/(c[-1]-c[-2]),0,1)
        else:out[:,j]=np.maximum(0,np.minimum((x-c[j-1])/(c[j]-c[j-1]),(c[j+1]-x)/(c[j+1]-c[j])))
    return out


def independent_memberships(x,model,rep):
    a=np.eye(5) if rep=='B' else np.array([[1,0,0],[1,0,0],[0,1,0],[0,0,1],[0,0,1]],float)
    if rep=='E':a[[0,1,3,4],1]=.25
    return [hats(np.log1p(x[:,0]),model.vocabulary.centers[0]),(x[:,1,None]==[1,2,3]).astype(float),
            *[a[x[:,j].astype(int)-1] for j in (2,3,4)]]


def stat(w,y):
    mass=float(w.sum());ss=float(w@w);positive=float(w@y)
    q=positive/mass if mass else np.nan
    n=int(np.count_nonzero(w>0));ne=mass*mass/ss if ss else 0.
    return {'N':n,'M':mass,'n_eff':ne,'positive_count':int(np.sum((w>0)&(y==1))),
            'negative_count':int(np.sum((w>0)&(y==0))),'weighted_positive':positive,
            'weighted_negative':mass-positive,'q':q,'delta':q-y.mean(),'prior':float(y.mean()),
            'support_pass':n>=30 and mass>=15 and ne>=30}


def union(w,y):
    u=np.max(w,axis=1) if w.shape[1] else np.zeros(len(y));total=float(w.sum());mass=float(u.sum());ss=float(u@u)
    pos=float(u[y==1].mean());neg=float(u[y==0].mean())
    return {'positive_coverage':pos,'negative_coverage':neg,'balanced_coverage':(pos+neg)/2,
        'union_N':int(np.count_nonzero(u)),'union_M':mass,'union_n_eff':mass*mass/ss if ss else 0.,
        'total_rule_M':total,'redundant_M':total-mass,'redundancy_fraction':(total-mass)/total if total else 0.}


def evidence(w,y,delta):
    records=[stat(w[:,j],y) for j in range(w.shape[1])]
    valid=np.array([r['support_pass'] and abs(d)>1e-12 and abs(r['delta'])>1e-12 and np.sign(d)==np.sign(r['delta']) for d,r in zip(delta,records)])
    strength=np.array([min(abs(d),abs(r['delta'])) if ok else 0. for d,r,ok in zip(delta,records,valid)])
    return records,valid,strength


def boot_expanded(w,y,delta,indices):
    # Repeated bootstrap people are materialized, avoiding the producer's
    # multiplicity-matrix implementation and its cached validity masks.
    ww=w[indices];yy=y[indices];_,valid,strength=evidence(ww,yy,delta)
    return {'raw_Cb':union(ww,yy)['balanced_coverage'],'Cb':union(ww[:,valid],yy)['balanced_coverage'],
        'Ab':union(ww*strength,yy)['balanced_coverage'],'redundancy_fraction':union(ww,yy)['redundancy_fraction']}


class IndependentReview(unittest.TestCase):
    def test_rq1_frozen_artifacts(self):
        if not (ROOT/"results/rq1/completion.json").exists():
            self.skipTest("Run RQ1 before checking its generated artifacts")
        out=ROOT/'results/rq1';data=load_dataset(ROOT/'data/raw/optima.dat');splits=pd.read_csv(ROOT/'data/splits.csv')
        freeze=json.loads((out/'freeze.json').read_text());completion=json.loads((out/'completion.json').read_text())
        paths={**freeze['source_sha256'],freeze['protocol']:freeze['protocol_sha256'],'data/splits.csv':freeze['splits_sha256']}
        self.assertTrue(all(sha(ROOT/p)==h for p,h in paths.items()))
        self.assertEqual(sha(out/'freeze.json'),completion['freeze_sha256']);self.assertEqual(data.source_hash,freeze['data_sha256'])
        np.testing.assert_array_equal(splits.person_id,data.ids)
        frames={name:pd.read_csv(out/(name+'.csv'),float_precision='round_trip') for name in
                ('inner_rules','rules','inner_budget_curve','outer_budget_curve','budget_selection','person_predictions','selected_summary_ci','paired_summary_comparisons')}
        count=0;max_error=0.;models_checked=0;rule_rows=0;curve_rows=0;caches={};inner_curves={};points={}
        def eq(actual,expected):
            nonlocal count,max_error
            count+=1;np.testing.assert_allclose(actual,expected,atol=1e-9,rtol=1e-11,equal_nan=True)
            if np.isfinite(actual) and np.isfinite(expected):max_error=max(max_error,float(abs(actual-expected)))
        for fold in range(5):
            outer_train=np.flatnonzero(splits.outer_fold.to_numpy()!=fold);outer_test=np.flatnonzero(splits.outer_fold.to_numpy()==fold)
            for rep in REPS:
                for inner in [None,0,1,2]:
                    if inner is None:tr,te=outer_train,outer_test;suffix='';rn='rules';cn='outer_budget_curve'
                    else:
                        iv=splits[f'inner_fold_outer_{fold}'].to_numpy();tr=outer_train[iv[outer_train]!=inner];te=outer_train[iv[outer_train]==inner]
                        suffix=f'_inner_{inner}';rn='inner_rules';cn='inner_budget_curve'
                    model=pickle.loads((out/f'models/{rep}/outer_{fold}{suffix}.pkl').read_bytes());models_checked+=1
                    np.testing.assert_array_equal(model.train_ids,data.ids[tr]);np.testing.assert_array_equal(model.validation_ids,data.ids[te])
                    np.testing.assert_array_equal(model.train_x,data.x[tr]);np.testing.assert_array_equal(model.train_y,data.y[tr])
                    self.assertFalse(set(model.train_ids)&set(data.ids[outer_test]) if inner is not None else set(model.train_ids)&set(model.validation_ids))
                    np.testing.assert_array_equal(model.vocabulary.centers[0],np.unique(np.quantile(np.log1p(data.x[tr,0]),[0,.5,1])))
                    np.testing.assert_array_equal(model.prior,data.y[tr].mean(axis=0));np.testing.assert_array_equal(model.thresholds,[0.,0.])
                    hh=hashlib.sha256(json.dumps(model.config,sort_keys=True).encode());hh.update(model.config['candidate_pool_model_hash'].encode());hh.update(model.thresholds.tobytes())
                    self.assertEqual(hh.hexdigest(),model.model_hash)
                    mt=independent_memberships(data.x[tr],model,rep);mv=independent_memberships(data.x[te],model,rep)
                    rr=frames[rn];rr=rr[(rr.outer_fold==fold)&(rr.representation==rep)]
                    cc=frames[cn];cc=cc[(cc.outer_fold==fold)&(cc.representation==rep)]
                    if inner is not None:rr=rr[rr.inner_fold==inner];cc=cc[cc.inner_fold==inner]
                    for p,task in enumerate(TASKS):
                        rs=rr[rr.task==task].sort_values('rank');mat=[];trainmat=[];delta=[];directions=[];ants=[]
                        for _,r in rs.iterrows():
                            ant=tuple((FEATURES.index(f),model.vocabulary.term_names[FEATURES.index(f)].index(t)) for f,t in json.loads(r.antecedent));ants.append(ant)
                            tw=np.minimum.reduce([mt[f][:,t] for f,t in ant]);vw=np.minimum.reduce([mv[f][:,t] for f,t in ant]);trainmat.append(tw);mat.append(vw)
                            a=stat(tw,data.y[tr,p]);b=stat(vw,data.y[te,p]);delta.append(a['delta']);rule_rows+=1
                            for label,values in [('train',a),('test',b)]:
                                for key,value in values.items():eq(r[label+'_'+key],value)
                            smooth=(a['weighted_positive']+5*a['prior'])/(a['M']+5)
                            eq(r.q_smooth,smooth);eq(r.J,abs(smooth-a['prior'])*np.sqrt(a['M']/len(tr))/len(ant))
                            directions.append(abs(a['delta'])>1e-12 and abs(b['delta'])>1e-12 and np.sign(a['delta'])==np.sign(b['delta']))
                        w=np.column_stack(mat) if mat else np.empty((len(te),0));trainw=np.column_stack(trainmat) if trainmat else np.empty((len(tr),0));delta=np.array(delta)
                        self.assertTrue(np.all(np.diff(rs.J.to_numpy())<=1e-14))
                        k=len(model.rules[p]);self.assertEqual([r.antecedent for r in model.rules[p]],ants[:k])
                        np.testing.assert_allclose(model.rule_weights[p],trainw[:,:k],atol=1e-14,rtol=1e-13)
                        self.assertTrue(rs.candidate_pool_model_hash.eq(model.config['candidate_pool_model_hash']).all())
                        for j,rule in enumerate(model.rules[p]):
                            row=rs.iloc[j]
                            for field in ('q','delta','N','M','n_eff','positive_count','weighted_positive'):
                                eq(getattr(rule,field),row['train_'+field])
                            eq(rule.q_smooth,row.q_smooth);eq(rule.J,row.J)
                        stats,valid,strength=evidence(w,data.y[te,p],delta)
                        np.testing.assert_array_equal(rs.direction_reproduced,directions);np.testing.assert_array_equal(rs.effective_summary,valid)
                        np.testing.assert_allclose(rs.reproduced_effect_strength,strength,atol=1e-14,rtol=1e-13)
                        curves=[]
                        for _,row in cc[cc.task==task].sort_values('K').iterrows():
                            cut=min(int(row.K),len(ants));cw=w[:,:cut];good=valid[:cut]
                            raw=union(cw,data.y[te,p]);effective=union(cw[:,good],data.y[te,p]);assoc=union(cw*strength[:cut],data.y[te,p])
                            for prefix,values in [('',raw),('effective_',effective)]:
                                for key,value in values.items():eq(row[prefix+key],value)
                            eq(row.association_balanced_coverage,assoc['balanced_coverage']);eq(row.effective_rules,int(good.sum()));eq(row.actual_rules,cut)
                            curves.append((effective['balanced_coverage'],assoc['balanced_coverage']));curve_rows+=1
                        if inner is not None:inner_curves[(rep,fold,p,inner)]=np.array(curves)
                        else:
                            caches[(rep,fold,p)]=(w[:,:k],data.y[te,p],delta[:k])
                            archive=np.load(out/f'memberships/{rep}/outer_{fold}.npz')
                            np.testing.assert_array_equal(archive['person_ids'],data.ids[te]);self.assertEqual(str(archive['model_hash']),model.model_hash)
                            np.testing.assert_allclose(archive['weights_'+task],w,atol=1e-14,rtol=1e-13)
                            # Explicit per-rule max-min inference; reference has the
                            # identical activations and every consequent set to prior.
                            grid=model.output_grid;basis=hats(grid,[0.,.5,1.]).T
                            rawY=np.zeros((len(te),len(grid)));neutralY=rawY.copy();priorbeta=hats([model.prior[p]],[0.,.5,1.])[0]
                            for j,r in enumerate(model.rules[p]):
                                beta=hats([r.q_smooth],[0.,.5,1.])[0];np.testing.assert_allclose(beta,r.beta,atol=1e-14)
                                for t in range(3):
                                    rawY=np.maximum(rawY,np.minimum(np.minimum(w[:,j,None],beta[t]),basis[t]))
                                    neutralY=np.maximum(neutralY,np.minimum(np.minimum(w[:,j,None],priorbeta[t]),basis[t]))
                            fallbackY=np.max(np.minimum(priorbeta[:,None],basis),axis=0);fallback=float(fallbackY@grid/fallbackY.sum())
                            def centroid(v):return np.divide(v@grid,v.sum(axis=1),out=np.full(len(te),fallback),where=v.sum(axis=1)>0)
                            z,z0=centroid(rawY),centroid(neutralY);pp=frames['person_predictions'];pp=pp[(pp.representation==rep)&(pp.outer_fold==fold)&(pp.task==task)].set_index('person_id').loc[data.ids[te]]
                            self.assertTrue(pp.model_hash.eq(model.model_hash).all())
                            np.testing.assert_allclose(pp.score,z,atol=1e-13);np.testing.assert_allclose(pp.neutral_reference,z0,atol=1e-13)
                            np.testing.assert_allclose(pp.contrast,z-z0,atol=1e-13)
                            expected=np.where(z-z0>1e-12,'above',np.where(z-z0 < -1e-12,'below','equal'))
                            np.testing.assert_array_equal(pp.relative_score_state,expected)
        # Select from independent inner curves, never from outer curves/labels.
        for _,row in frames['budget_selection'].iterrows():
            p=TASKS.index(row.task);values=np.mean([inner_curves[(row.representation,int(row.outer_fold),p,j)] for j in range(3)],axis=0)
            maxima=values.max(axis=0);eligible=np.all(values>=float(row.retention)*maxima,axis=1);chosen=int(np.flatnonzero(eligible)[0])
            eq(row.K,chosen);eq(row.inner_max_Cb,maxima[0]);eq(row.inner_max_Ab,maxima[1]);eq(row.inner_selected_Cb,values[chosen,0]);eq(row.inner_selected_Ab,values[chosen,1])
        self.assertEqual(len(frames['budget_selection']),90)
        pred=frames['person_predictions'];self.assertTrue(pred.groupby(['representation','task','person_id']).size().eq(1).all())
        self.assertTrue(pred.groupby(['representation','task']).person_id.nunique().eq(1522).all())
        draws=np.load(out/'bootstrap_draws.npz');indices_to_check=np.unique(np.linspace(0,1999,64,dtype=int));expected_draws={key:np.zeros(len(indices_to_check)) for key in draws.files}
        rng=np.random.default_rng(20261211)
        for fold in range(5):
            n=len(caches[('B',fold,0)][1]);counts=np.vstack([rng.multinomial(n,np.full(n,1/n),size=50) for _ in range(40)])
            for rep in REPS:
                for p,task in enumerate(TASKS):
                    w,y,delta=caches[(rep,fold,p)];values=boot_expanded(w,y,delta,np.arange(n))
                    for metric,value in values.items():points[(rep,task,metric)]=points.get((rep,task,metric),0)+value/5
                    for j,b in enumerate(indices_to_check):
                        values=boot_expanded(w,y,delta,np.repeat(np.arange(n),counts[b]))
                        for metric,value in values.items():expected_draws[f'{rep}_{task}_{metric}'][j]+=value/5
        for key,expected in expected_draws.items():np.testing.assert_allclose(draws[key][indices_to_check],expected,atol=1e-12,rtol=1e-11)
        for _,row in frames['selected_summary_ci'].iterrows():
            values=draws[f'{row.representation}_{row.task}_{row.metric}'];eq(row.estimate,points[(row.representation,row.task,row.metric)])
            low,high=np.quantile(values[np.isfinite(values)],[.025,.975]);eq(row.low,low);eq(row.high,high);eq(row.valid_draws,int(np.isfinite(values).sum()))
        for _,row in frames['paired_summary_comparisons'].iterrows():
            a,b=row.contrast.split('-');values=draws[f'{a}_{row.task}_{row.metric}']-draws[f'{b}_{row.task}_{row.metric}']
            eq(row.estimate,points[(a,row.task,row.metric)]-points[(b,row.task,row.metric)])
            low,high=np.quantile(values[np.isfinite(values)],[.025,.975]);eq(row.low,low);eq(row.high,high);eq(row.valid_draws,int(np.isfinite(values).sum()))
        result={'status':'passed','scope':'RQ1 only; read-only source review and independent artifact arithmetic; no model retraining',
            'models_checked':models_checked,'rule_rows_recomputed':rule_rows,'prefix_curve_rows_recomputed':curve_rows,'budget_selections_recomputed':90,
            'exact_score_predictions_recomputed':len(pred),'bootstrap_replicates_independently_expanded':len(indices_to_check),
            'bootstrap_strata':5,'bootstrap_model_task_groups':6,'all_interval_quantiles_checked':len(frames['selected_summary_ci'])+len(frames['paired_summary_comparisons']),
            'numerical_assertions':count,'max_scalar_absolute_difference':max_error,'author_arithmetic_audit_used':False,
            'limitations':['64 of 2000 complete bootstrap replicates independently recomputed; all saved-draw interval quantiles checked',
                'Prefix model hashes checked against frozen candidate-pool identities; entire candidate-pool hash not independently reconstructed',
                'RQ2 and RQ3 implementations are outside this review; no claim of independent scientific confirmation'],
            'hashes':{p:sha(ROOT/p) for p in ['connected/budget.py','PROTOCOL.md','results/rq1/freeze.json','results/rq1/completion.json','tests/test_independent_review.py']}}
        (ROOT/'results/independent_review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')

    def test_neutral_counterfactual_and_empty_support(self):
        if not (ROOT/"results/rq1/models/E/outer_0.pkl").exists():
            self.skipTest("Run RQ1 before checking its fitted models")
        from connected.budget import predict_with_reference,prefix_model
        path=ROOT/'results/rq1/models/E/outer_0.pkl';model=pickle.loads(path.read_bytes())
        rules=tuple(tuple(replace(r,beta=hats([model.prior[p]],[0.,.5,1.])[0]) for r in rr) for p,rr in enumerate(model.rules))
        neutral=replace(model,rules=rules);x=model.train_x[::17]
        np.testing.assert_allclose(predict_with_reference(neutral,x)['contrast'],0,atol=1e-14)
        empty=predict_with_reference(prefix_model(model,(0,0)),x)
        np.testing.assert_array_equal(empty['contrast'],np.zeros((len(x),2)))
        self.assertFalse(empty['supported'].any())


if __name__=='__main__':unittest.main()
