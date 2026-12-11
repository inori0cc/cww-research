"""One/two-field rules learned only from the supplied training people."""
from dataclasses import dataclass,asdict,replace
from itertools import combinations,product
from pathlib import Path
import hashlib
import json
import pickle
import numpy as np
from .vocabulary import FEATURES,TASKS,fit_vocabulary,linear_memberships
from .data import hash_ids

ALGORITHM_VERSION='cww-rq1-v1.1-20261210'


@dataclass(frozen=True)
class LearnedRule:
    antecedent: tuple
    target: int
    q: float
    q_smooth: float
    delta: float
    N: int
    M: float
    n_eff: float
    positive_count: int
    weighted_positive: float
    J: float
    beta: np.ndarray


@dataclass(frozen=True)
class FrozenModel:
    fold_id: str
    train_ids: np.ndarray
    train_ids_hash: str
    train_x: np.ndarray
    train_y: np.ndarray
    vocabulary: object
    rules: tuple
    rule_weights: tuple
    thresholds: np.ndarray
    output_grid: np.ndarray
    prior: np.ndarray
    config: dict
    model_hash: str
    validation_ids: np.ndarray
    version: str=ALGORITHM_VERSION


def _config(config):
    return {'n_features':5,'distance_terms':3,'hard':False,'K':6,'tie_break':'center','perturb':0.,'min_N':30,'min_M':15.,'min_neff':30.,'shrinkage':5.,'output_points':201,**config}


def _model_hash(config,ids,x,y,vocab,rules,thresholds):
    h=hashlib.sha256()
    h.update(ALGORITHM_VERSION.encode()); h.update(json.dumps(config,sort_keys=True).encode()); h.update(hash_ids(ids).encode())
    for a in (x,y,*vocab.centers,thresholds): h.update(np.ascontiguousarray(a).tobytes())
    for rr in rules:
        for r in rr: h.update(repr((r.antecedent,r.q_smooth,r.N,r.M,r.n_eff)).encode())
    return h.hexdigest()


def fit_rules(train_x,train_y,train_ids,config=None,fold_id='',thresholds=None,validation_ids=None):
    config=_config(config or {})
    x=np.array(train_x,dtype=np.float64,copy=True).reshape(-1,5)
    y=np.array(train_y,dtype=np.int64,copy=True).reshape(-1,2)
    ids=np.array(train_ids,dtype=np.int64,copy=True)
    if len(np.unique(ids))!=len(ids) or len(x)!=len(y) or len(x)!=len(ids):
        raise ValueError('Training must contain one row per unique person.')
    if config['n_features'] not in (2,5): raise ValueError('Only registered two/five-input families.')
    vocab=fit_vocabulary(x,config['distance_terms'],config['hard'],config['tie_break'],config['perturb'])
    ms=vocab.memberships(x); fields=range(config['n_features']); candidates=[]; weights=[]
    prior=y.mean(axis=0)
    for length in (1,2):
        for selected in combinations(fields,length):
            for terms in product(*(range(ms[j].shape[1]) for j in selected)):
                antecedent=tuple(zip(selected,terms))
                w=np.minimum.reduce([ms[j][:,t] for j,t in antecedent])
                M=float(w.sum()); N=int(np.count_nonzero(w)); sumsq=float(w@w)
                neff=M*M/sumsq if sumsq else 0.
                if N<config['min_N'] or M<config['min_M'] or neff<config['min_neff']: continue
                candidates.append((antecedent,N,M,neff)); weights.append(w)
    W=np.column_stack(weights) if weights else np.zeros((len(x),0),float)
    rules=[]; rule_weights=[]
    for p in range(2):
        rr=[]
        for j,(ant,N,M,neff) in enumerate(candidates):
            pos=float(W[:,j]@y[:,p]); q=pos/M; smooth=(pos+config['shrinkage']*prior[p])/(M+config['shrinkage'])
            J=abs(smooth-prior[p])*np.sqrt(M/len(x))/len(ant)
            rr.append((j,LearnedRule(ant,p,q,float(smooth),float(q-prior[p]),N,M,neff,int(np.count_nonzero((W[:,j]>0)&(y[:,p]==1))),pos,float(J),linear_memberships([smooth],[0,.5,1])[0])))
        rr.sort(key=lambda ir:(-ir[1].J,len(ir[1].antecedent),tuple((FEATURES[j],vocab.term_names[j][t]) for j,t in ir[1].antecedent)))
        rr=rr[:int(config['K'])]
        rules.append(tuple(r for _,r in rr)); rule_weights.append(W[:,[j for j,_ in rr]])
    thresholds=np.array([.5,.5] if thresholds is None else thresholds,dtype=np.float64)
    validation_ids=np.asarray([] if validation_ids is None else validation_ids,dtype=np.int64)
    grid=np.linspace(0,1,int(config['output_points']))
    rules=tuple(rules); rule_weights=tuple(rule_weights)
    h=_model_hash(config,ids,x,y,vocab,rules,thresholds)
    for a in (x,y,ids,thresholds,grid,prior,validation_ids,*rule_weights): a.setflags(write=False)
    return FrozenModel(str(fold_id),ids,hash_ids(ids),x,y,vocab,rules,rule_weights,thresholds,grid,prior,config,h,validation_ids)


def with_thresholds(model,thresholds):
    t=np.asarray(thresholds,dtype=np.float64).copy(); t.setflags(write=False)
    h=_model_hash(model.config,model.train_ids,model.train_x,model.train_y,model.vocabulary,model.rules,t)
    return replace(model,thresholds=t,model_hash=h)


def save_model(model,path):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_bytes(pickle.dumps(model,protocol=5)); tmp.replace(path)


def load_model(path):
    return pickle.loads(Path(path).read_bytes())


def rule_records(model,test_x=None,test_y=None):
    rows=[]
    tm=model.vocabulary.memberships(test_x) if test_x is not None else None
    for p,rr in enumerate(model.rules):
        test_prior=float(np.asarray(test_y)[:,p].mean()) if test_y is not None else None
        for rank,r in enumerate(rr):
            d=asdict(r); d.pop('beta'); d['antecedent']=json.dumps([(FEATURES[j],model.vocabulary.term_names[j][t]) for j,t in r.antecedent]); d.update(target=TASKS[p],rank=rank+1,fold_id=model.fold_id,model_hash=model.model_hash,train_ids_hash=model.train_ids_hash,antecedent_length=len(r.antecedent),train_prior=float(model.prior[p]),beta=json.dumps(r.beta.tolist()))
            if tm is not None:
                w=np.minimum.reduce([tm[j][:,t] for j,t in r.antecedent]); M=float(w.sum()); N=int(np.count_nonzero(w)); pos=float(w@np.asarray(test_y)[:,p]); neff=M*M/float(w@w) if M else 0.
                q=pos/M if M else None; delta=q-test_prior if M else None
                d.update(test_N=N,test_M=M,test_n_eff=neff,test_q=q,test_delta=delta,test_prior=test_prior,test_positive_count=int(np.count_nonzero((w>0)&(np.asarray(test_y)[:,p]==1))),test_weighted_positive=pos,test_support_pass=bool(N>=30 and M>=15 and neff>=30),direction_reproduced=bool(np.sign(delta)==np.sign(r.delta)) if delta is not None else None)
            rows.append(d)
    return rows
