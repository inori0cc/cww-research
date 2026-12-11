"""Exact registered discrete Mamdani engine; scores are not probabilities."""
import numpy as np
from .vocabulary import linear_memberships


def output_memberships(u):
    return linear_memberships(u,[0.,.5,1.])


def output_from_heights(heights,grid):
    """Distributivity makes three output heights exactly equivalent to all r,k."""
    b=output_memberships(grid).T
    return np.max(np.minimum(np.asarray(heights)[..., :,None],b),axis=-2)


def mapped_prior_scores(model):
    yy=output_from_heights(output_memberships(model.prior),model.output_grid)
    return (yy*model.output_grid).sum(axis=-1)/yy.sum(axis=-1)


def infer_activations(model,activations,evidence=True):
    activations=tuple(np.asarray(a,dtype=np.float64) for a in activations)
    n=activations[0].shape[0]; Y=np.zeros((n,2,len(model.output_grid))); fallback=np.zeros((n,2),bool)
    N=np.zeros((n,2),int); M=np.zeros((n,2)); neff=np.zeros((n,2)); heights=np.zeros((n,2,3))
    for p,aa in enumerate(activations):
        if aa.shape!=(n,len(model.rules[p])): raise ValueError('Rule activation shape mismatch.')
        if len(model.rules[p]):
            beta=np.stack([r.beta for r in model.rules[p]])
            heights[:,p]=np.max(np.minimum(aa[:,:,None],beta[None,:,:]),axis=1)
            Y[:,p]=output_from_heights(heights[:,p],model.output_grid)
            if evidence:
                # Bounded batches avoid allocating n_inputs*n_train*n_rules.
                for start in range(0,n,32):
                    stop=min(start+32,n)
                    v=np.max(aa[start:stop,None,:]*model.rule_weights[p][None,:,:],axis=2)
                    N[start:stop,p]=np.count_nonzero(v>0,axis=1); M[start:stop,p]=v.sum(axis=1)
                    den=np.square(v).sum(axis=1)
                    neff[start:stop,p]=np.divide(np.square(M[start:stop,p]),den,out=np.zeros(stop-start),where=den>0)
        fallback[:,p]=Y[:,p].sum(axis=1)==0
    den=Y.sum(axis=2)
    score=np.divide((Y*model.output_grid).sum(axis=2),den,out=np.broadcast_to(mapped_prior_scores(model),(n,2)).copy(),where=den>0)
    return {'scores':score,'Y':Y,'heights':heights,'activations':activations,'N':N,'M':M,'n_eff':neff,'supported':(N>=model.config['min_N'])&(M>=model.config['min_M'])&(neff>=model.config['min_neff']),'fallback':fallback}


def infer_matches(model,matches,evidence=True):
    n=np.asarray(matches[0]).shape[0]; aa=[]
    for rr in model.rules:
        aa.append(np.column_stack([np.minimum.reduce([matches[j][:,t] for j,t in r.antecedent]) for r in rr]) if rr else np.empty((n,0)))
    return infer_activations(model,tuple(aa),evidence=evidence)


def predict_exact(model,x,evidence=True):
    """Singleton inputs: no artificial +/-5% interval is introduced."""
    x=np.asarray(x,dtype=np.float64).reshape(-1,5)
    result=infer_matches(model,model.vocabulary.memberships(x),evidence=evidence)
    result['out_of_domain']=model.vocabulary.out_of_domain(x)
    return result
