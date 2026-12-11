"""Person-level metrics and paired bootstrap for frozen out-of-fold outputs."""
import numpy as np
from sklearn.metrics import average_precision_score,precision_recall_curve,f1_score,precision_score,recall_score,balanced_accuracy_score


def choose_threshold(y,scores):
    y=np.asarray(y,dtype=int); scores=np.asarray(scores,dtype=float)
    precision,recall,thresholds=precision_recall_curve(y,scores)
    den=precision[:-1]+recall[:-1]
    f=np.divide(2*precision[:-1]*recall[:-1],den,out=np.zeros_like(den),where=den>0)
    if not len(thresholds): return float('inf')
    best=np.flatnonzero(np.isclose(f,f.max(),rtol=0,atol=1e-14))
    return float(thresholds[best[-1]])


def classification_metrics(y,scores,threshold,pred=None):
    y=np.asarray(y,dtype=int); scores=np.asarray(scores,dtype=float)
    pred=scores>=threshold if pred is None else np.asarray(pred,dtype=bool)
    return {'n':len(y),'positive_count':int(y.sum()),'AP':float(average_precision_score(y,scores)),'F1':float(f1_score(y,pred,zero_division=0)),'precision':float(precision_score(y,pred,zero_division=0)),'recall':float(recall_score(y,pred,zero_division=0)),'balanced_accuracy':float(balanced_accuracy_score(y,pred))}


def _ap_many(y,scores,counts):
    """Weighted AP for bootstrap multiplicities, preserving tied-score groups."""
    order=np.argsort(-scores,kind='stable'); yy=y[order]; ss=scores[order]; cc=counts[:,order]
    ends=np.r_[np.flatnonzero(np.diff(ss)!=0),len(ss)-1]
    tp=np.cumsum(cc*yy,axis=1)[:,ends]; total=np.cumsum(cc,axis=1)[:,ends]
    inc=np.diff(np.column_stack([np.zeros(len(cc)),tp]),axis=1)
    precision=np.divide(tp,total,out=np.zeros_like(tp,dtype=float),where=total>0)
    positives=tp[:,-1]
    return np.divide((inc*precision).sum(axis=1),positives,out=np.zeros(len(cc)),where=positives>0)


def _f1_many(y,pred,counts):
    tp=counts@((y==1)&pred); fp=counts@((y==0)&pred); fn=counts@((y==1)&~pred); den=2*tp+fp+fn
    return np.divide(2*tp,den,out=np.zeros(len(counts)),where=den>0)


def paired_bootstrap(y,a,b,pred_a=None,pred_b=None,n_boot=2000,seed=20261210):
    y=np.asarray(y,int); a=np.asarray(a,float); b=np.asarray(b,float)
    rng=np.random.default_rng(seed); ap=[]; f1=[]
    for start in range(0,n_boot,100):
        count=rng.multinomial(len(y),np.full(len(y),1/len(y)),size=min(100,n_boot-start))
        ap.extend((_ap_many(y,a,count)-_ap_many(y,b,count)).tolist())
        if pred_a is not None: f1.extend((_f1_many(y,np.asarray(pred_a,bool),count)-_f1_many(y,np.asarray(pred_b,bool),count)).tolist())
    result={'n_bootstrap':n_boot,'unit':'person','AP_difference':float(average_precision_score(y,a)-average_precision_score(y,b)),'AP_low':float(np.quantile(ap,.025)),'AP_high':float(np.quantile(ap,.975)),'uncertainty_scope':'conditional_on_frozen_models'}
    if f1:
        result.update(F1_difference=float(f1_score(y,pred_a,zero_division=0)-f1_score(y,pred_b,zero_division=0)),F1_low=float(np.quantile(f1,.025)),F1_high=float(np.quantile(f1,.975)))
    return result
