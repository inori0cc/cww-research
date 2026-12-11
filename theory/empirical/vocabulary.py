"""Train-only Type-1 dictionaries. All public inputs use original units."""
from dataclasses import dataclass
import numpy as np

FEATURES=('distance_day_median','car_availability','price_attitude','schedule_attitude','transfer_attitude')
TASKS=('half','ga')


def linear_memberships(values,centers):
    """Ruspini linear hats with constant endpoint shoulders, without hardening."""
    values=np.asarray(values,dtype=np.float64).reshape(-1)
    centers=np.asarray(centers,dtype=np.float64)
    if len(centers)==1:
        return np.ones((len(values),1),dtype=np.float64)
    return np.column_stack([np.interp(values,centers,np.eye(len(centers))[k]) for k in range(len(centers))])


@dataclass(frozen=True)
class Vocabulary:
    centers: tuple
    hard: bool=False
    tie_break: str='center'
    requested_distance_terms: int=3
    perturb: float=0.0

    @property
    def term_names(self):
        n=len(self.centers[0])
        distance={1:('distance_constant',),3:('short','medium','long'),5:('very_short','short','medium','long','very_long')}.get(n,tuple(f'distance_{i}' for i in range(n)))
        return (distance,('always','sometimes','never'),('low','middle','high'),('low','middle','high'),('low','middle','high'))

    def membership(self,field,raw_values):
        if isinstance(field,str):
            field=FEATURES.index(field)
        v=np.asarray(raw_values,dtype=np.float64).reshape(-1)
        if not np.isfinite(v).all():
            raise ValueError('Unknown input must be represented explicitly, not as NaN.')
        if field==0:
            if np.any(v<0):
                raise ValueError('Distance must be nonnegative.')
            result=linear_memberships(np.log1p(v),self.centers[0])
        elif field==1:
            if not np.isin(v,[1,2,3]).all():
                raise ValueError('Car availability is categorical 1/2/3.')
            result=(v[:,None]==np.asarray(self.centers[1])[None,:]).astype(np.float64)
        else:
            if not np.isin(v,[1,2,3,4,5]).all():
                raise ValueError('Attitudes use only original valid ordinal responses 1..5.')
            result=linear_memberships(v,self.centers[field])
        if self.hard:
            n=result.shape[1]
            if self.tie_break=='left':
                priority=list(range(n))
            elif self.tie_break=='right':
                priority=list(reversed(range(n)))
            elif self.tie_break=='center':
                priority=sorted(range(n),key=lambda k:(abs(k-(n-1)/2),k))
            else:
                raise ValueError(self.tie_break)
            chosen=np.asarray(priority)[np.argmax(result[:,priority],axis=1)]
            result=np.eye(n,dtype=np.float64)[chosen]
        return result

    def memberships(self,x):
        x=np.asarray(x,dtype=np.float64).reshape(-1,5)
        return tuple(self.membership(j,x[:,j]) for j in range(5))

    def out_of_domain(self,x):
        x=np.asarray(x,dtype=np.float64).reshape(-1,5)
        d=np.log1p(x[:,0]); c=self.centers[0]
        return (d<c[0])|(d>c[-1])


def fit_vocabulary(x,distance_terms=3,hard=False,tie_break='center',perturb=0.0):
    x=np.asarray(x,dtype=np.float64).reshape(-1,5)
    if distance_terms not in (3,5):
        raise ValueError('Registered distance term counts are 3 and 5.')
    c=np.unique(np.quantile(np.log1p(x[:,0]),np.linspace(0,1,distance_terms)))
    if perturb and len(c)>2:
        initial=c.copy()
        c[1:-1]+=float(perturb)*np.minimum(np.diff(initial)[:-1],np.diff(initial)[1:])
        if not np.all(np.diff(c)>0):
            raise ValueError('Perturbed dictionary centers must remain ordered.')
    centers=(c,np.array([1.,2.,3.]),np.array([1.,3.,5.]),np.array([1.,3.,5.]),np.array([1.,3.,5.]))
    for a in centers:
        a.setflags(write=False)
    return Vocabulary(centers,bool(hard),tie_break,int(distance_terms),float(perturb))
