"""Attitude representations and rule fitting used by the final RQ study."""
from __future__ import annotations
from dataclasses import dataclass
from itertools import combinations, product
import hashlib
import json
import numpy as np
from .data import hash_ids
from .vocabulary import FEATURES, fit_vocabulary, linear_memberships
from .rule_learning import FrozenModel, LearnedRule

# Preserve the learner identity used by the original study.
VERSION = 'rq1-exploratory-v1-20261210'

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
