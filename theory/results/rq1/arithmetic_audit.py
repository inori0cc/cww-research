"""Read-only numerical reconstruction; writes only its own audit JSON.

Does not call the budget/curve/bootstrap implementation under audit.
Run from the study root with PYTHONPATH=. ../.venv/bin/python
results/rq1/arithmetic_audit.py.
"""
import hashlib
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd

from empirical.data import load_dataset
from empirical.inference import predict_exact, output_memberships


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'results/rq1'
DATA = load_dataset(ROOT / 'data/raw/optima.dat')
FOLDS = pd.read_csv(ROOT / 'data/splits.csv')
SELECTION = pd.read_csv(OUT / 'budget_selection.csv')
INNER = pd.read_csv(OUT / 'inner_budget_curve.csv')
OUTER = pd.read_csv(OUT / 'outer_budget_curve.csv')
PRED = pd.read_csv(OUT / 'person_predictions.csv')
CI = pd.read_csv(OUT / 'selected_summary_ci.csv')
DRAW = np.load(OUT / 'bootstrap_draws.npz')
FREEZE = json.loads((OUT / 'freeze.json').read_text())
TASKS = ('half', 'ga')
REPS = ('B', 'C', 'E')
ERR = {'curve': 0., 'bootstrap': 0., 'neutral_score': 0., 'raw_score': 0., 'point_estimate': 0.}
POINTS = {(r, p): np.zeros(4) for r in REPS for p in range(2)}
BOOT = {(r, p): np.zeros((3, 4)) for r in REPS for p in range(2)}
RNG = np.random.default_rng(FREEZE['bootstrap_seed'])


def independent(w, y, delta_train, count):
    """Direct rule loop and person loop reductions, not batched production code."""
    prior = sum(float(c) * int(label) for c, label in zip(count, y)) / sum(count)
    good, strength = [], []
    for column, dt in zip(w.T, delta_train):
        mass = sum(float(c) * float(v) for c, v in zip(count, column))
        support = sum(float(c) for c, v in zip(count, column) if v > 0)
        square = sum(float(c) * float(v) ** 2 for c, v in zip(count, column))
        neff = mass ** 2 / square if square else 0.
        q = sum(float(c) * float(v) * int(label) for c, v, label in zip(count, column, y)) / mass if mass else 0.
        dv = q - prior
        valid = support >= 30 and mass >= 15 and neff >= 30 and abs(dt) > 1e-12 and abs(dv) > 1e-12 and dt * dv > 0
        good.append(valid)
        strength.append(min(abs(dt), abs(dv)) if valid else 0.)
    raw = w.max(axis=1) if w.shape[1] else np.zeros(len(y))
    effective = w[:, good].max(axis=1) if any(good) else np.zeros(len(y))
    associated = (w * np.array(strength)).max(axis=1) if w.shape[1] else np.zeros(len(y))
    def balance(values):
        return .5 * sum(float(count[y == cls] @ values[y == cls]) / float(count[y == cls].sum()) for cls in (0, 1))
    total, unique = float(count @ w.sum(axis=1)), float(count @ raw)
    return np.array([balance(raw), balance(effective), balance(associated), (total - unique) / total if total else 0.])


for _, row in SELECTION.iterrows():
    subset = INNER[(INNER.representation == row.representation) & (INNER.outer_fold == row.outer_fold) & (INNER.task == row.task)]
    c = [subset[subset.K == k].effective_balanced_coverage.mean() for k in range(25)]
    a = [subset[subset.K == k].association_balanced_coverage.mean() for k in range(25)]
    expected = next(k for k in range(25) if c[k] >= row.retention * max(c) and a[k] >= row.retention * max(a))
    assert int(row.K) == expected

for fold in range(5):
    idx = np.flatnonzero(FOLDS.outer_fold.to_numpy() == fold)
    all_counts = RNG.multinomial(len(idx), np.full(len(idx), 1 / len(idx)), size=2000)
    for rep in REPS:
        model = pickle.loads((OUT / f'models/{rep}/outer_{fold}.pkl').read_bytes())
        assert not set(model.train_ids) & set(model.validation_ids)
        assert set(model.validation_ids) == set(DATA.ids[idx])
        assert np.array_equal(model.thresholds, [0., 0.])
        assert model.config['score_semantics'] == 'centroid_minus_same_activation_prior_counterfactual'
        assert np.array_equal(model.train_x, DATA.x[~np.isin(DATA.ids, model.validation_ids)])
        archive = np.load(OUT / f'memberships/{rep}/outer_{fold}.npz')
        assert np.array_equal(archive['person_ids'], DATA.ids[idx])
        exact = predict_exact(model, DATA.x[idx], evidence=False)
        for p, task in enumerate(TASKS):
            y = DATA.y[idx, p]
            w, dt = archive[f'weights_{task}'], archive[f'train_delta_{task}']
            chosen = int(SELECTION[(SELECTION.representation == rep) & (SELECTION.outer_fold == fold) & (SELECTION.task == task) & SELECTION.primary].K.iloc[0])
            assert len(model.rules[p]) == min(chosen, w.shape[1])
            for k in range(25):
                values = independent(w[:, :k], y, dt[:k], np.ones(len(y)))
                row = OUTER[(OUTER.representation == rep) & (OUTER.outer_fold == fold) & (OUTER.task == task) & (OUTER.K == k)].iloc[0]
                expected = row[['balanced_coverage', 'effective_balanced_coverage', 'association_balanced_coverage', 'redundancy_fraction']].to_numpy(float)
                ERR['curve'] = max(ERR['curve'], float(np.max(np.abs(values - expected))))
            POINTS[(rep, p)] += independent(w[:, :chosen], y, dt[:chosen], np.ones(len(y))) / 5
            for b in range(3):
                BOOT[(rep, p)][b] += independent(w[:, :chosen], y, dt[:chosen], all_counts[b]) / 5
            pred = PRED[(PRED.representation == rep) & (PRED.outer_fold == fold) & (PRED.task == task)].set_index('person_id').loc[DATA.ids[idx]]
            ERR['raw_score'] = max(ERR['raw_score'], float(np.max(np.abs(exact['scores'][:, p] - pred.score.to_numpy()))))
            beta = output_memberships([model.prior[p]])[0]
            words = output_memberships(model.output_grid)
            for i in range(len(idx)):
                activation = exact['activations'][p][i]
                # Explicitly rebuild each neutral rule and aggregate the full grid.
                yy = np.zeros(201)
                for ar in activation:
                    for term in range(3):
                        yy = np.maximum(yy, np.minimum(np.minimum(ar, beta[term]), words[:, term]))
                neutral = float(yy @ model.output_grid / yy.sum()) if yy.sum() else float(exact['scores'][i, p])
                ERR['neutral_score'] = max(ERR['neutral_score'], abs(neutral - float(pred.neutral_reference.iloc[i])))

for rep in REPS:
    for p, task in enumerate(TASKS):
        for j, metric in enumerate(('raw_Cb', 'Cb', 'Ab', 'redundancy_fraction')):
            estimate = float(CI[(CI.representation == rep) & (CI.task == task) & (CI.metric == metric)].estimate.iloc[0])
            ERR['point_estimate'] = max(ERR['point_estimate'], abs(POINTS[(rep, p)][j] - estimate))
            ERR['bootstrap'] = max(ERR['bootstrap'], float(np.max(np.abs(BOOT[(rep, p)][:, j] - DRAW[f'{rep}_{task}_{metric}'][:3]))))

for name, value in ERR.items():
    assert value < 1e-12, (name, value)
source_matches = all(hashlib.sha256((ROOT / path).read_bytes()).hexdigest() == value for path, value in FREEZE['source_sha256'].items())
assert source_matches
assert hashlib.sha256((ROOT / FREEZE['protocol']).read_bytes()).hexdigest() == FREEZE['protocol_sha256']
result = {'audit_kind': 'author_self_audit_independent_arithmetic_not_external_review',
          'selection_rows_checked': len(SELECTION), 'outer_curve_rows_checked': len(OUTER),
          'models_checked': 15, 'person_scores_checked': len(PRED), 'bootstrap_draws_per_representation_task_checked': 3,
          'maximum_absolute_errors': ERR, 'all_execution_source_hashes_match': source_matches,
          'protocol_hash_matches': True, 'passed': True}
(OUT / 'arithmetic_audit.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
