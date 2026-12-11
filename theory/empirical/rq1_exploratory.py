"""Separate exploratory A–E attitude encodings and six binary logistic probes.

Run ``python -m empirical.rq1_exploratory --root .``. No original model, RQ1
source, result, or RQ2 dictionary is changed. All prespecified configurations run.
"""
from __future__ import annotations
from dataclasses import dataclass
from itertools import combinations,product
from pathlib import Path
import argparse
import hashlib
import inspect
import json
import pickle
import sys
import time
import warnings
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder,StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.exceptions import ConvergenceWarning
from sklearn.metrics import average_precision_score,f1_score
from .data import load_dataset,hash_ids,SEED
from .vocabulary import FEATURES,TASKS,fit_vocabulary,linear_memberships
from .rule_learning import FrozenModel,LearnedRule,save_model,rule_records
from .inference import predict_exact
from .evaluation import choose_threshold,classification_metrics,_ap_many,_f1_many

VERSION='rq1-exploratory-v1-20261210'
CONFIGURATIONS=((3,12),(3,6),(5,12),(5,6))
REPRESENTATIONS=('A','B','C','D','E')
PROBES={'distance_car':(), 'plus_price':(2,), 'plus_schedule':(3,), 'plus_transfer':(4,), 'all_ordinal':(2,3,4), 'all_onehot':(2,3,4)}
CONTRASTS=(('B','A'),('C','B'),('D','C'),('E','C'),('D','B'))
ORIGINAL_SOURCES=('data.py','vocabulary.py','rule_learning.py','inference.py','evaluation.py','rq1.py')


def attitude_embedding(representation):
    if representation=='B': return np.eye(5,dtype=np.float64)
    if representation=='C': return np.array([[1,0,0],[1,0,0],[0,1,0],[0,0,1],[0,0,1]],float)
    if representation=='D': return np.array([[1,0,0],[1,.25,0],[0,1,0],[0,.25,1],[0,0,1]],float)
    if representation=='E': return np.array([[1,.25,0],[1,.25,0],[0,1,0],[0,.25,1],[0,.25,1]],float)
    if representation=='A': return np.empty((5,0),dtype=float)
    raise ValueError(representation)


@dataclass(frozen=True)
class ExploratoryVocabulary:
    base: object
    representation: str

    @property
    def centers(self):
        att=np.array([1.,2.,3.,4.,5.]) if self.representation=='B' else np.array([1.,3.,5.])
        return self.base.centers[:2]+(att,att,att)

    @property
    def term_names(self):
        terms=tuple(f'agreement_{k}' for k in range(1,6)) if self.representation=='B' else ('low','middle','high')
        return self.base.term_names[:2]+(terms,terms,terms)

    @property
    def hard(self): return False

    def membership(self,field,raw_values):
        if isinstance(field,str): field=FEATURES.index(field)
        if field<2 or self.representation=='A': return self.base.membership(field,raw_values)
        values=np.asarray(raw_values,dtype=float).reshape(-1)
        if not np.isin(values,[1,2,3,4,5]).all(): raise ValueError('Only valid original attitude responses are allowed.')
        return attitude_embedding(self.representation)[values.astype(int)-1]

    def memberships(self,x):
        x=np.asarray(x,dtype=float).reshape(-1,5)
        return tuple(self.membership(j,x[:,j]) for j in range(5))

    def out_of_domain(self,x): return self.base.out_of_domain(x)


def fit_exploratory(x,y,ids,representation,distance_terms,K,fold_id='',thresholds=None,validation_ids=None):
    """Registered learner, with only the explicitly listed encoding replaced."""
    x=np.array(x,dtype=np.float64,copy=True).reshape(-1,5); y=np.array(y,dtype=np.int64,copy=True).reshape(-1,2); ids=np.asarray(ids,dtype=np.int64).copy()
    if len(x)!=len(y) or len(ids)!=len(x) or len(np.unique(ids))!=len(ids): raise ValueError('One row per training person is required.')
    n_features=2 if representation=='A' else 5
    base=fit_vocabulary(x,distance_terms,hard=False); vocabulary=ExploratoryVocabulary(base,representation)
    ms=vocabulary.memberships(x); candidate=[]; weights=[]; candidate_count=0
    for length in (1,2):
        for fields in combinations(range(n_features),length):
            for terms in product(*(range(ms[j].shape[1]) for j in fields)):
                candidate_count+=1; ant=tuple(zip(fields,terms)); w=np.minimum.reduce([ms[j][:,t] for j,t in ant])
                N=int(np.count_nonzero(w)); M=float(w.sum()); ss=float(w@w); neff=M*M/ss if ss else 0.
                if N<30 or M<15 or neff<30: continue
                candidate.append((ant,N,M,neff));weights.append(w)
    W=np.column_stack(weights) if weights else np.zeros((len(x),0)); prior=y.mean(axis=0); rules=[]; selected_weights=[]
    for p in range(2):
        items=[]
        for j,(ant,N,M,neff) in enumerate(candidate):
            pos=float(W[:,j]@y[:,p]); q=pos/M; smooth=(pos+5*prior[p])/(M+5)
            J=abs(smooth-prior[p])*np.sqrt(M/len(x))/len(ant)
            rule=LearnedRule(ant,p,q,float(smooth),float(q-prior[p]),N,M,neff,int(np.count_nonzero((W[:,j]>0)&(y[:,p]==1))),pos,float(J),linear_memberships([smooth],[0,.5,1])[0])
            items.append((j,rule))
        items.sort(key=lambda pair:(-pair[1].J,len(pair[1].antecedent),tuple((FEATURES[j],vocabulary.term_names[j][t]) for j,t in pair[1].antecedent)))
        selected=items[:K]; rules.append(tuple(r for _,r in selected)); selected_weights.append(W[:,[j for j,_ in selected]])
    config={'n_features':n_features,'distance_terms':distance_terms,'hard':False,'K':K,'min_N':30,'min_M':15.,'min_neff':30.,'shrinkage':5.,'output_points':201,'representation':representation,'alpha':.25,'exploratory':True,'version':VERSION}
    thresholds=np.array([.5,.5] if thresholds is None else thresholds,float); validation_ids=np.asarray([] if validation_ids is None else validation_ids,dtype=np.int64); grid=np.linspace(0,1,201)
    h=hashlib.sha256();h.update(json.dumps(config,sort_keys=True).encode());h.update(hash_ids(ids).encode())
    for a in (x,y,*vocabulary.centers,attitude_embedding(representation),thresholds):h.update(np.ascontiguousarray(a).tobytes())
    for rr in rules:
        for r in rr:h.update(repr((r.antecedent,r.q_smooth,r.N,r.M,r.n_eff)).encode())
    for a in (x,y,ids,thresholds,validation_ids,grid,prior,*selected_weights):a.setflags(write=False)
    model=FrozenModel(str(fold_id),ids,hash_ids(ids),x,y,vocabulary,tuple(rules),tuple(selected_weights),thresholds,grid,prior,config,h.hexdigest(),validation_ids,VERSION)
    stats={'candidate_count':candidate_count,'support_eligible_candidate_count':len(candidate),'actual_distance_terms':len(base.centers[0]),'attitude_terms_per_field':0 if representation=='A' else attitude_embedding(representation).shape[1],'distinct_attitude_codes':0 if representation=='A' else len(np.unique(attitude_embedding(representation),axis=0)),'maximum_rules_per_task':K}
    return model,stats


def probe_features(x):
    x=np.array(x,dtype=float,copy=True).reshape(-1,5);x[:,0]=np.log1p(x[:,0]);return x


def make_probe(name,C):
    if name not in PROBES:raise ValueError(name)
    numeric=[0]+([] if name=='all_onehot' else list(PROBES[name]))
    transformers=[('numeric',StandardScaler(),numeric),('car',OneHotEncoder(categories=[[1.,2.,3.]],handle_unknown='error',sparse_output=False),[1])]
    if name=='all_onehot':transformers.append(('attitudes',OneHotEncoder(categories=[[1.,2.,3.,4.,5.]]*3,handle_unknown='error',sparse_output=False),[2,3,4]))
    # sklearn >=1.10 renamed C to alpha=1/C without changing the estimator.
    regularization={'alpha':1./float(C)} if 'alpha' in inspect.signature(LogisticRegression).parameters else {'C':float(C)}
    return Pipeline([('preprocess',ColumnTransformer(transformers,remainder='drop')),('classifier',LogisticRegression(**regularization,solver='lbfgs',max_iter=2000,random_state=SEED))])


def _json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def _sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def freeze_protocol(root,dataset):
    out=root/'results/rq1_exploratory';out.mkdir(parents=True,exist_ok=True)
    code={'exploratory_source':_sha(root/'empirical/rq1_exploratory.py'),'protocol_text':_sha(root/'docs/RQ1_EXPLORATORY_PROTOCOL.md'),'original_sources':{f:_sha(root/'empirical'/f) for f in ORIGINAL_SOURCES}}
    frozen={'version':VERSION,'exploratory_after_main_results':True,'n_people':len(dataset.ids),'positive_half':int(dataset.y[:,0].sum()),'positive_ga':int(dataset.y[:,1].sum()),'source_sha256':dataset.source_hash,'person_ids_hash':hash_ids(dataset.ids),'splits_sha256':_sha(root/'data/splits.csv'),'fixed_configurations':[{'distance_terms':g,'K':k,'primary':(g,k)==(3,12)} for g,k in CONFIGURATIONS],'representations':{rep:attitude_embedding(rep).tolist() for rep in REPRESENTATIONS},'primary_contrasts':list(CONTRASTS),'probe_specs':PROBES,'probe_C':[.1,1.,10.],'outer_folds':5,'inner_folds':3,'bootstrap':2000,'intervals':{'pairwise':.95,'primary_AP_ten_contrasts_bonferroni_nominal':.995},'no_llm':True,'code':code}
    path=out/'frozen_protocol.json'
    if path.exists() and json.loads(path.read_text(encoding='utf-8'))!=json.loads(json.dumps(frozen)):
        raise ValueError('Existing exploratory run has a different frozen identity; preserve it before an explicitly documented revision.')
    _json(path,frozen)
    rows=[]
    for rep in REPRESENTATIONS:
        for response,embedding in enumerate(attitude_embedding(rep),1):rows.append({'representation':rep,'raw_response':response,'embedding':json.dumps(embedding.tolist()),'dimension':len(embedding),'source_kind':'design_prior','primary_activation':float(max(embedding)) if len(embedding) else None,'alpha':.25,'normalized':False})
    pd.DataFrame(rows).to_csv(out/'attitude_embeddings.csv',index=False)
    return frozen


def run_cww(root,dataset,splits):
    out=root/'results/rq1_exploratory';rows=[];rules=[];capacities=[];inner_rows=[]
    for g,K in CONFIGURATIONS:
        config=f'd{g}_K{K}';primary=(g,K)==(3,12)
        for fold in range(5):
            tr=np.flatnonzero(splits.outer_fold.to_numpy()!=fold);te=np.flatnonzero(splits.outer_fold.to_numpy()==fold)
            for rep in REPRESENTATIONS:
                oof=np.empty((len(tr),2));inner_ids=[]
                for j in range(3):
                    mask=splits.iloc[tr][f'inner_fold_outer_{fold}'].to_numpy()==j;itr=tr[~mask];va=tr[mask]
                    if set(dataset.ids[itr])&set(dataset.ids[va]):raise AssertionError('Inner ID overlap')
                    model,stats=fit_exploratory(dataset.x[itr],dataset.y[itr],dataset.ids[itr],rep,g,K,f'{fold}/inner_{j}')
                    oof[mask]=predict_exact(model,dataset.x[va],evidence=False)['scores']
                    inner_ids.append({'inner_fold':j,'train_ids_hash':hash_ids(dataset.ids[itr]),'validation_ids_hash':hash_ids(dataset.ids[va]),'model_hash':model.model_hash,'train_people':len(itr),'validation_people':len(va),**stats})
                thresholds=[choose_threshold(dataset.y[tr,p],oof[:,p]) for p in range(2)]
                target=out/'inner_oof'/config/f'outer_{fold}';target.mkdir(parents=True,exist_ok=True)
                np.savez_compressed(target/f'{rep}.npz',person_ids=dataset.ids[tr],y=dataset.y[tr],scores=oof,inner_folds=splits.iloc[tr][f'inner_fold_outer_{fold}'].to_numpy())
                _json(target/f'{rep}_identity.json',{'source_kind':'observed','exploratory':True,'fold':fold,'configuration':config,'representation':rep,'inner_models':inner_ids})
                for p,task in enumerate(TASKS):inner_rows.append({'configuration':config,'representation':rep,'outer_fold':fold,'task':task,'inner_AP':float(average_precision_score(dataset.y[tr,p],oof[:,p])),'threshold':thresholds[p],'K_was_selected':False,'distance_terms_were_selected':False,'train_ids_hash':hash_ids(dataset.ids[tr])})
                model,stats=fit_exploratory(dataset.x[tr],dataset.y[tr],dataset.ids[tr],rep,g,K,fold,thresholds,dataset.ids[te])
                save_model(model,out/'models'/config/f'outer_{fold}'/f'{rep}.pkl');pred=predict_exact(model,dataset.x[te])
                capacities.append({'configuration':config,'primary':primary,'representation':rep,'outer_fold':fold,'train_n':len(tr),'test_n':len(te),'train_ids_hash':model.train_ids_hash,'validation_ids_hash':hash_ids(dataset.ids[te]),'model_hash':model.model_hash,**stats})
                rules.extend({'configuration':config,'primary':primary,'representation':rep,'source_kind':'observed','analysis_kind':'exploratory',**r} for r in rule_records(model,dataset.x[te],dataset.y[te]))
                for p,task in enumerate(TASKS):
                    for j,i in enumerate(te):rows.append({'analysis_kind':'exploratory','source_kind':'observed','model_type':'cww','configuration':config,'primary':primary,'representation':rep,'outer_fold':fold,'person_id':int(dataset.ids[i]),'task':task,'y':int(dataset.y[i,p]),'score':float(pred['scores'][j,p]),'threshold':float(thresholds[p]),'prediction':int(pred['scores'][j,p]>=thresholds[p]),'fallback':bool(pred['fallback'][j,p]),'supported':bool(pred['supported'][j,p]),'out_of_domain':bool(pred['out_of_domain'][j]),'N':int(pred['N'][j,p]),'M':float(pred['M'][j,p]),'n_eff':float(pred['n_eff'][j,p]),'rule_count':len(model.rules[p]),'mean_antecedent_length':float(np.mean([len(r.antecedent) for r in model.rules[p]])) if model.rules[p] else 0.,'candidate_count':stats['candidate_count'],'eligible_candidate_count':stats['support_eligible_candidate_count'],'model_hash':model.model_hash,'train_ids_hash':model.train_ids_hash})
            print(f'Exploratory CWW {config} fold {fold} complete.',flush=True)
    pred=pd.DataFrame(rows);rr=pd.DataFrame(rules)
    pred.to_csv(out/'cww_person_predictions.csv',index=False);rr.to_csv(out/'cww_rules.csv',index=False);pd.DataFrame(capacities).to_csv(out/'cww_capacity.csv',index=False);pd.DataFrame(inner_rows).to_csv(out/'cww_inner_selection.csv',index=False)
    summary=summarize(pred,rr);summary.to_csv(out/'cww_summary.csv',index=False)
    return pred,summary


def run_probes(root,dataset,splits):
    out=root/'results/rq1_exploratory';X=probe_features(dataset.x);rows=[];tuning=[];selection=[];coefficients=[]
    for fold in range(5):
        tr=np.flatnonzero(splits.outer_fold.to_numpy()!=fold);te=np.flatnonzero(splits.outer_fold.to_numpy()==fold)
        for name in PROBES:
            for p,task in enumerate(TASKS):
                candidates=[]
                for C in (.1,1.,10.):
                    oof=np.empty(len(tr))
                    for j in range(3):
                        mask=splits.iloc[tr][f'inner_fold_outer_{fold}'].to_numpy()==j;itr=tr[~mask];va=tr[mask]
                        model=make_probe(name,C)
                        with warnings.catch_warnings():
                            warnings.simplefilter('error',ConvergenceWarning);model.fit(X[itr],dataset.y[itr,p])
                        oof[mask]=model.predict_proba(X[va])[:,1]
                    ap=float(average_precision_score(dataset.y[tr,p],oof));threshold=choose_threshold(dataset.y[tr,p],oof)
                    candidates.append((C,ap,threshold,oof));tuning.append({'probe':name,'outer_fold':fold,'task':task,'C':C,'inner_AP':ap,'threshold':threshold,'train_ids_hash':hash_ids(dataset.ids[tr])})
                C,ap,threshold,oof=min(candidates,key=lambda c:(-c[1],c[0]))
                model=make_probe(name,C)
                with warnings.catch_warnings():
                    warnings.simplefilter('error',ConvergenceWarning);model.fit(X[tr],dataset.y[tr,p])
                score=model.predict_proba(X[te])[:,1];path=out/'models/logistic'/f'outer_{fold}';path.mkdir(parents=True,exist_ok=True)
                payload={'pipeline':model,'pretransform':'copy x then x[:,0]=np.log1p(x[:,0]); original five-column order','probe':name,'task':task,'C':C,'threshold':threshold,'train_ids':dataset.ids[tr],'validation_ids':dataset.ids[te],'train_ids_hash':hash_ids(dataset.ids[tr]),'analysis_kind':'exploratory','version':VERSION}
                content=pickle.dumps(payload,protocol=5);(path/f'{name}_{task}.pkl').write_bytes(content);model_hash=hashlib.sha256(content).hexdigest()
                np.savez_compressed(path/f'{name}_{task}_inner_oof.npz',person_ids=dataset.ids[tr],y=dataset.y[tr,p],scores=oof)
                selection.append({'probe':name,'outer_fold':fold,'task':task,'C':C,'inner_AP':ap,'threshold':threshold,'feature_dimension':int(model.named_steps['classifier'].n_features_in_),'iterations':int(model.named_steps['classifier'].n_iter_[0]),'train_ids_hash':hash_ids(dataset.ids[tr]),'validation_ids_hash':hash_ids(dataset.ids[te]),'model_hash':model_hash})
                feature_names=model.named_steps['preprocess'].get_feature_names_out()
                for feature,coef in zip(feature_names,model.named_steps['classifier'].coef_[0]):coefficients.append({'probe':name,'outer_fold':fold,'task':task,'feature':str(feature),'coefficient':float(coef),'C':C,'interpretation':'predictive coefficient, not causal'})
                for j,i in enumerate(te):rows.append({'analysis_kind':'exploratory','source_kind':'observed','model_type':'logistic','configuration':'C_inner_selected','primary':False,'representation':name,'outer_fold':fold,'person_id':int(dataset.ids[i]),'task':task,'y':int(dataset.y[i,p]),'score':float(score[j]),'threshold':float(threshold),'prediction':int(score[j]>=threshold),'C':C,'model_hash':model_hash,'train_ids_hash':hash_ids(dataset.ids[tr])})
        print(f'Exploratory logistic six probes fold {fold} complete.',flush=True)
    pred=pd.DataFrame(rows);pred.to_csv(out/'probe_person_predictions.csv',index=False);pd.DataFrame(tuning).to_csv(out/'probe_inner_selection.csv',index=False);pd.DataFrame(selection).to_csv(out/'probe_selected_models.csv',index=False);pd.DataFrame(coefficients).to_csv(out/'probe_coefficients.csv',index=False)
    summary=summarize(pred);summary.to_csv(out/'probe_summary.csv',index=False)
    return pred,summary


def summarize(pred,rules=None):
    rows=[]
    for (model_type,configuration,rep,task),group in pred.groupby(['model_type','configuration','representation','task'],sort=False):
        for fold in ['pooled',*range(5)]:
            p=group if fold=='pooled' else group[group.outer_fold==fold]
            row={'analysis_kind':'exploratory','model_type':model_type,'configuration':configuration,'primary':bool(p.primary.iloc[0]),'representation':rep,'task':task,'outer_fold':fold,**classification_metrics(p.y,p.score,0,pred=p.prediction)}
            if model_type=='cww':
                r=rules[(rules.configuration==configuration)&(rules.representation==rep)&(rules.target==task)]
                if fold!='pooled':r=r[r.fold_id.astype(str)==str(fold)]
                row.update(fallback_ratio=float(p.fallback.mean()),evidence_coverage=float(p.supported.mean()),rule_coverage=float((~p.fallback).mean()),mean_rule_count=float(p.rule_count.mean()),mean_antecedent_length=float(p.mean_antecedent_length.mean()),candidate_count=float(p.candidate_count.mean()),mean_eligible_candidate_count=float(p.eligible_candidate_count.mean()),heldout_rule_support_fraction=float(r.test_support_pass.mean()) if len(r) else None,direction_reproduction=float(r.direction_reproduced.mean()) if len(r) else None,mean_abs_test_delta=float(r.test_delta.abs().mean()) if len(r) else None)
            rows.append(row)
    return pd.DataFrame(rows)


def bootstrap_results(root,cww,probes):
    out=root/'results/rq1_exploratory';allpred=pd.concat([cww,probes],ignore_index=True);contrasts=[];model_intervals=[]
    ids=np.sort(cww.person_id.unique())
    for p,task in enumerate(TASKS):
        table={};distribution={}
        for key,g in allpred[allpred.task==task].groupby(['model_type','configuration','representation']):
            if g.person_id.nunique()!=len(ids) or len(g)!=len(ids):raise AssertionError('Duplicate or missing held-out person')
            g=g.set_index('person_id').loc[ids];table[key]=(g.y.to_numpy(int),g.score.to_numpy(float),g.prediction.to_numpy(bool));distribution[key]={'AP':[],'F1':[]}
        rng=np.random.default_rng(SEED+200+p)
        for _ in range(20):
            count=rng.multinomial(len(ids),np.full(len(ids),1/len(ids)),size=100)
            for key,(y,s,pr) in table.items():
                distribution[key]['AP'].extend(_ap_many(y,s,count).tolist());distribution[key]['F1'].extend(_f1_many(y,pr,count).tolist())
        for key in table:
            for metric,values in distribution[key].items():model_intervals.append({'analysis_kind':'exploratory','model_type':key[0],'configuration':key[1],'representation':key[2],'task':task,'metric':metric,'low':float(np.quantile(values,.025)),'high':float(np.quantile(values,.975)),'n':len(ids),'bootstrap_replicates':2000,'uncertainty_scope':'conditional_on_fitted_models'})
        specs=[]
        for g,K in CONFIGURATIONS:
            config=f'd{g}_K{K}'
            specs.extend((f'{a}-{b}',('cww',config,a),('cww',config,b),(g,K)==(3,12)) for a,b in CONTRASTS)
        specs.extend((f'{name}-distance_car',('logistic','C_inner_selected',name),('logistic','C_inner_selected','distance_car'),False) for name in PROBES if name!='distance_car')
        specs.append(('all_onehot-all_ordinal',('logistic','C_inner_selected','all_onehot'),('logistic','C_inner_selected','all_ordinal'),False))
        for label,a,b,primary in specs:
            y,sa,pa=table[a];yb,sb,pb=table[b]
            if not np.array_equal(y,yb):raise AssertionError('Paired label mismatch')
            row={'analysis_kind':'exploratory','comparison':label,'model_type':a[0],'configuration':a[1],'primary':primary,'task':task,'n_people':len(ids),'n_bootstrap':2000,'uncertainty_scope':'conditional_on_frozen_models','interval_use':'estimation_not_confirmatory_selection'}
            for metric in ('AP','F1'):
                difference=np.asarray(distribution[a][metric])-np.asarray(distribution[b][metric]);actual=average_precision_score(y,sa)-average_precision_score(y,sb) if metric=='AP' else f1_score(y,pa,zero_division=0)-f1_score(y,pb,zero_division=0)
                row.update({metric+'_difference':float(actual),metric+'_low':float(np.quantile(difference,.025)),metric+'_high':float(np.quantile(difference,.975))})
                if metric=='AP' and primary:row.update(AP_low_995=float(np.quantile(difference,.0025)),AP_high_995=float(np.quantile(difference,.9975)),AP_995_family_size=10)
            contrasts.append(row)
        print(f'Exploratory paired bootstrap {task}: 2000 people resamples.',flush=True)
    c=pd.DataFrame(contrasts);c.to_csv(out/'paired_comparisons.csv',index=False);pd.DataFrame(model_intervals).to_csv(out/'model_bootstrap_intervals.csv',index=False)
    return c


def write_interpretation(root,cww_summary,probe_summary,comparisons):
    out=root/'results/rq1_exploratory';primary=cww_summary[(cww_summary.primary)&(cww_summary.outer_fold=='pooled')]
    text=['# RQ1 探索性态度编码结果','', '本轮使用已看过主结果的同一 1,522 人和固定划分。以下为探索性结果，不能升级为独立确证。主配置为距离三词、K12；另外三个固定配置完整保留。','', '| 表示 | 半价 AP | GA AP | 半价 F1／平衡准确率 | GA F1／平衡准确率 | 候选／筛选后候选均数 |','|---|---:|---:|---:|---:|---:|']
    for rep in REPRESENTATIONS:
        h=primary[(primary.representation==rep)&(primary.task=='half')].iloc[0];g=primary[(primary.representation==rep)&(primary.task=='ga')].iloc[0]
        text.append(f'| {rep} | {h.AP:.4f} | {g.AP:.4f} | {h.F1:.4f} / {h.balanced_accuracy:.4f} | {g.F1:.4f} / {g.balanced_accuracy:.4f} | {h.candidate_count:.0f} / {h.mean_eligible_candidate_count:.1f} |')
    text+=['','A 不使用态度；B 使用原始五档单点词项；C 使用三个硬组；D 保留五档区别并弱共享 middle；E 保留 C 的三个信息组并弱共享 middle。弱激活 .25，不归一化。','', '| 主对比 | 任务 | AP 差值 | 配对 95% 区间 | 名义 99.5% 区间 |','|---|---|---:|---:|---:|']
    for _,r in comparisons[comparisons.primary].iterrows():text.append(f'| {r.comparison} | {r.task} | {r.AP_difference:+.4f} | [{r.AP_low:+.4f}, {r.AP_high:+.4f}] | [{r.AP_low_995:+.4f}, {r.AP_high_995:+.4f}] |')
    text+=['','区间按人配对重抽样 2,000 次，条件于冻结模型；99.5% 是十个主 AP 比较的 Bonferroni 敏感性。它们不包含重新训练不确定性，也不据此选择表示或改变 RQ2。','', '| Logistic 探针 | 半价 AP | GA AP |','|---|---:|---:|']
    use=probe_summary[probe_summary.outer_fold=='pooled']
    for name in PROBES:
        h=use[(use.representation==name)&(use.task=='half')].iloc[0];g=use[(use.representation==name)&(use.task=='ga')].iloc[0];text.append(f'| {name} | {h.AP:.4f} | {g.AP:.4f} |')
    text+=['','这些是二元持票分类器。序数输入假设 log-odds 随各态度的数值线性变化；one-hot 放宽这一形状假设。所有 scaler、C 选择和 F1 阈值均只使用相应训练／内层数据。逐字段加入量及全部 one-hot 对序数的差值见 `paired_comparisons.csv`。','', 'C 与 E 保存相同三档信息，比较反映固定学习程序中共享激活的影响。B 与 D 均区分五档，但 B 的候选空间更大；同 K 不等于相同模型容量。D 与 C 同时改变信息区分和共享，不能单独称为模糊重叠的作用。探针结果用于检查规则架构依赖，不证明信息不存在，也不支持因果解释。','', '按折结果、实际规则数、支持覆盖与留出方向复现见 `cww_summary.csv`；逐条规则见 `cww_rules.csv`；候选空间与筛选量见 `cww_capacity.csv`。所有四种固定配置及负结果均保留。原主 RQ1 和 RQ2 未替换。']
    (out/'interpretation.md').write_text('\n'.join(text)+'\n',encoding='utf-8')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--root',type=Path,default=Path('.'));args=parser.parse_args(argv)
    root=args.root.resolve();started=time.monotonic();dataset=load_dataset(root/'data/raw/optima.dat');splits=pd.read_csv(root/'data/splits.csv')
    if not np.array_equal(dataset.ids,splits.person_id.to_numpy()):raise AssertionError('Frozen split rows do not match person cohort.')
    frozen=freeze_protocol(root,dataset);cww,cs=run_cww(root,dataset,splits);probes,ps=run_probes(root,dataset,splits);comparisons=bootstrap_results(root,cww,probes);write_interpretation(root,cs,ps,comparisons)
    unchanged=all(_sha(root/'empirical'/f)==sha for f,sha in frozen['code']['original_sources'].items())
    if not unchanged:raise AssertionError('An original RQ1 source changed during exploratory execution.')
    _json(root/'results/rq1_exploratory/completion.json',{'version':VERSION,'status':'executed','exploratory':True,'n_people':len(dataset.ids),'cww_representations':5,'fixed_configurations':4,'outer_folds':5,'inner_folds':3,'logistic_probes':6,'bootstrap_replicates':2000,'main_AP_contrasts':10,'all_pairwise_contrasts':len(comparisons),'all_original_RQ1_sources_unchanged':unchanged,'frozen_protocol_sha256':_sha(root/'results/rq1_exploratory/frozen_protocol.json'),'elapsed_seconds':time.monotonic()-started,'python':sys.version,'sklearn':sklearn.__version__,'logistic_regularization_api':'alpha=1/C' if 'alpha' in inspect.signature(LogisticRegression).parameters else 'C','no_llm':True})
    print(f'Exploratory RQ1 complete in {time.monotonic()-started:.1f}s',flush=True)


if __name__=='__main__':
    # Canonical module identity is necessary for portable pickle vocabulary types.
    from empirical.rq1_exploratory import main as canonical_main
    canonical_main()
