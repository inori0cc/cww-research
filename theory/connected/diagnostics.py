"""Descriptive audit of distinctions erased by coarse attitude categories.

No model is trained or selected. These twelve fixed contrasts use the historical
cohort already analysed, not new confirmatory observations or causal effects.
"""
from pathlib import Path
import argparse
import json
import numpy as np
import pandas as pd

FIELDS = ('price_attitude', 'schedule_attitude', 'transfer_attitude')
PAIRS = ((1, 2), (4, 5))
TASKS = ('half', 'ga')


def run(root):
    root = Path(root)
    people = pd.read_csv(root / 'data/people.csv')
    rng = np.random.default_rng(20261212)
    rows = []
    for field in FIELDS:
        for left, right in PAIRS:
            for task in TASKS:
                a = people.loc[people[field] == left, 'y_' + task].to_numpy(int)
                b = people.loc[people[field] == right, 'y_' + task].to_numpy(int)
                # Independent within-group person resampling for an unadjusted
                # descriptive difference; binary sums are exactly binomial.
                da = rng.binomial(len(a), a.mean(), 2000) / len(a)
                db = rng.binomial(len(b), b.mean(), 2000) / len(b)
                diffs = db - da
                lo, hi = np.quantile(diffs, [.025, .975])
                slo, shi = np.quantile(diffs, [.05 / 24, 1 - .05 / 24])
                rows.append(dict(field=field, task=task, left=left, right=right,
                    left_n=len(a), right_n=len(b), left_positive=int(a.sum()),
                    right_positive=int(b.sum()), left_rate=float(a.mean()),
                    right_rate=float(b.mean()), difference_right_minus_left=float(b.mean()-a.mean()),
                    low95=float(lo), high95=float(hi), low_bonferroni12=float(slo),
                    high_bonferroni12=float(shi), both_N_at_least30=len(a)>=30 and len(b)>=30,
                    source_kind='observed_descriptive_posthoc', bootstrap=2000,
                    unit='person_within_response_group', adjusted_for_covariates=False))
    out=root/'results/diagnostics';out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out/'coarsened_answer_pairs.csv',index=False)
    (out/'identity.json').write_text(json.dumps(dict(n_people=len(people),fields=FIELDS,
        pairs=PAIRS, tasks=TASKS, seed=20261212, model_selection_affected=False,
        status='descriptive_exploratory', note='No outer-fold independence or causal interpretation. Wide-tail intervals use only 2000 bootstrap draws and are approximate.'),indent=2)+'\n')
    return pd.DataFrame(rows)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--root',default='.')
    print(run(parser.parse_args().root).to_string(index=False))
