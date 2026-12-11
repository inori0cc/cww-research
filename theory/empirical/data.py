"""Hash-verified Optima loading, isolation of conflicts, and person-level folds."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold
from .vocabulary import FEATURES

DATA_URL='https://raw.githubusercontent.com/michelbierlaire/biogeme/master/src/biogeme/data/data/optima.dat'
EXPECTED_SHA256='78448c51d116020c33a13a85de690a6d2e8650418e26fc86a7ae32b2f631601c'
SEED=20261210
RAW_PERSONAL=('CarAvail','LifSty02','LifSty14','Mobil16','HalfFareST','GenAbST')


def hash_ids(ids):
    return hashlib.sha256('\n'.join(map(str,sorted(map(int,ids)))).encode('utf-8')).hexdigest()


def aggregate_people(raw):
    rows=[]
    for person_id,g in raw.groupby('ID',sort=True):
        consistent=all(g[c].nunique(dropna=False)==1 for c in RAW_PERSONAL)
        values={c:(g[c].iloc[0] if g[c].nunique(dropna=False)==1 else np.nan) for c in RAW_PERSONAL}
        d=pd.to_numeric(g.distance_km,errors='raise')
        valid=np.isfinite(d)&(d>=0)
        median=float(d[valid].median()) if valid.any() else np.nan
        attitudes=all(values[c] in [1,2,3,4,5] for c in RAW_PERSONAL[1:4])
        labels=all(values[c] in [1,2] for c in RAW_PERSONAL[4:])
        inputs=bool(valid.any() and values['CarAvail'] in [1,2,3] and attitudes)
        eligible=bool(consistent and inputs and labels)
        rows.append(dict(person_id=int(person_id),source_kind='observed',distance_day_median=median,
            car_availability=values['CarAvail'],price_attitude=values['LifSty02'],schedule_attitude=values['LifSty14'],transfer_attitude=values['Mobil16'],
            y_half=int(values['HalfFareST']==1) if values['HalfFareST'] in [1,2] else np.nan,
            y_ga=int(values['GenAbST']==1) if values['GenAbST'] in [1,2] else np.nan,
            chain_count=len(g),valid_distance_count=int(valid.sum()),zero_distance_count=int((valid&(d==0)).sum()),
            missing_distance_count=int((~valid).sum()),consistent=consistent,attitudes_valid=attitudes,
            inputs_valid=inputs,labels_valid=labels,zero_eligible=eligible,main_eligible=bool(eligible and median>0),data_version=EXPECTED_SHA256))
    return pd.DataFrame(rows)


@dataclass(frozen=True)
class PersonDataset:
    people: pd.DataFrame
    x: np.ndarray
    y: np.ndarray
    ids: np.ndarray
    source_hash: str


def load_dataset(path,include_zero=False,verify=True):
    path=Path(path); digest=hashlib.sha256(path.read_bytes()).hexdigest()
    if verify and digest!=EXPECTED_SHA256:
        raise ValueError(f'Optima SHA-256 mismatch: {digest}')
    raw=pd.read_csv(path,sep='\t')
    if verify and (raw.shape!=(2265,117) or raw.ID.nunique()!=1763):
        raise ValueError('Unexpected raw table shape or person count.')
    people=aggregate_people(raw)
    key='zero_eligible' if include_zero else 'main_eligible'
    cohort=people.loc[people[key]].reset_index(drop=True)
    if verify:
        actual=[int(people.shape[0]),int(people.attitudes_valid.sum()),int(people.zero_eligible.sum()),int(people.main_eligible.sum())]
        if actual!=[1763,1576,1524,1522]:
            raise ValueError(f'Cohort counts changed: {actual}')
        if int(cohort.y_half.sum())!=(759 if include_zero else 758) or int(cohort.y_ga.sum())!=170:
            raise ValueError('Cohort label counts do not match protocol.')
    return PersonDataset(cohort,cohort[list(FEATURES)].to_numpy(np.float64),cohort[['y_half','y_ga']].to_numpy(np.int64),cohort.person_id.to_numpy(np.int64),digest)


def prepare_data(root):
    root=Path(root); path=root/'data/raw/optima.dat'
    dataset=load_dataset(path)
    raw=pd.read_csv(path,sep='\t'); people=aggregate_people(raw)
    people.to_csv(root/'data/cohort_manifest.csv',index=False,encoding='utf-8')
    dataset.people.to_csv(root/'data/people.csv',index=False,encoding='utf-8')
    stages=[]
    masks=[np.ones(len(people),bool),people.attitudes_valid,people.zero_eligible,people.main_eligible]
    for name,mask in zip(('all_ids','valid_attitudes','valid_five_inputs_two_labels','positive_distance_main'),masks):
        p=people.loc[mask]
        stages.append(dict(stage=name,n=len(p),half_positive=int(p.y_half.sum()),ga_positive=int(p.y_ga.sum()),both_positive=int(((p.y_half==1)&(p.y_ga==1)).sum())))
    pd.DataFrame(stages).to_csv(root/'data/cohort_flow.csv',index=False)
    manifest={'source_url':DATA_URL,'sha256':dataset.source_hash,'bytes':path.stat().st_size,'rows':len(raw),'columns':len(raw.columns),'persons':int(raw.ID.nunique()),'conflicted_persons':people.loc[~people.consistent,'person_id'].tolist(),'features':FEATURES,'seed':SEED,'notes':['Historical unweighted person cohort; no claim of current population representativeness.','Zero-distance records retained separately, not declared erroneous.','Raw file is downloaded for local reproduction; redistribution follows source licensing.']}
    (root/'data/provenance.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    return dataset


def make_splits(dataset,seed=SEED):
    """Each person appears once as outer test; inner assignment is local to outer training."""
    n=len(dataset.ids); outer=np.full(n,-1,int); inner=np.full((n,5),-1,int)
    cv=StratifiedKFold(n_splits=5,shuffle=True,random_state=seed)
    for f,(tr,te) in enumerate(cv.split(dataset.x,dataset.y[:,1])):
        outer[te]=f
        icv=StratifiedKFold(n_splits=3,shuffle=True,random_state=seed+f+1)
        for j,(_,va) in enumerate(icv.split(dataset.x[tr],dataset.y[tr,1])):
            inner[tr[va],f]=j
    result=pd.DataFrame({'person_id':dataset.ids,'outer_fold':outer,'y_half':dataset.y[:,0],'y_ga':dataset.y[:,1]})
    for f in range(5):
        result[f'inner_fold_outer_{f}']=inner[:,f]
    return result
