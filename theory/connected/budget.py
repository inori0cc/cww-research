"""Nested selection of a small, balanced, association-preserving rule prefix.

Run only after the study protocol is frozen: ``python -m connected.budget
--root . --protocol PROTOCOL.md``. Models retain the registered Mamdani
engine. Their zero thresholds apply to a same-activation prior contrast,
not person-classification scores. No outer label participates in selection.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import platform
import time

import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import average_precision_score

from empirical.data import hash_ids, load_dataset
from empirical.inference import mapped_prior_scores, output_from_heights, output_memberships, predict_exact
from empirical.rq1_exploratory import attitude_embedding, fit_exploratory
from empirical.rule_learning import save_model
from empirical.vocabulary import FEATURES, TASKS


VERSION = 'connected-budget-v1'
REPRESENTATIONS = ('B', 'C', 'E')
MAX_K = 24
RETENTIONS = (.90, .95, 1.)
SIGN_TOLERANCE = 1e-12
BOOTSTRAPS = 2000
SEED = 20261211


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def reserve_run(out, identity):
    """A recorded run is immutable, including incomplete/failed executions."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    with (out / 'freeze.json').open('x', encoding='utf-8') as stream:
        json.dump(identity, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def rule_statistics(weights, y):
    w = np.asarray(weights, float)
    y = np.asarray(y, int)
    if w.shape != y.shape or w.ndim != 1 or not np.isfinite(w).all() or np.any((w < 0) | (w > 1)):
        raise ValueError('Rule weights must be finite memberships aligned with people.')
    n = int(np.count_nonzero(w > 0))
    mass = float(w.sum())
    squared = float(w @ w)
    positive = float(w @ y)
    q = positive / mass if mass else float('nan')
    prior = float(y.mean())
    neff = mass * mass / squared if squared else 0.
    return {'N': n, 'M': mass, 'n_eff': neff, 'positive_count': int(np.count_nonzero((w > 0) & (y == 1))),
            'negative_count': int(np.count_nonzero((w > 0) & (y == 0))), 'weighted_positive': positive,
            'weighted_negative': mass - positive, 'q': q, 'delta': q - prior, 'prior': prior,
            'support_pass': bool(n >= 30 and mass >= 15 and neff >= 30)}


def reproduced_direction(train_delta, test_delta):
    return bool(np.isfinite(test_delta) and abs(train_delta) > SIGN_TOLERANCE
                and abs(test_delta) > SIGN_TOLERANCE and np.sign(train_delta) == np.sign(test_delta))


def valid_summary(train_delta, stats):
    return bool(stats['N'] >= 30 and stats['M'] >= 15 and stats['n_eff'] >= 30
                and reproduced_direction(train_delta, stats['delta']))


def summary_strength(train_delta, stats):
    return min(abs(float(train_delta)), abs(float(stats['delta']))) if valid_summary(train_delta, stats) else 0.


def coverage_metrics(weights, y):
    """Person union is max, not sum; both outcome classes receive weight 1/2."""
    w = np.asarray(weights, float)
    y = np.asarray(y, int)
    if w.ndim != 2 or len(w) != len(y) or not np.isfinite(w).all() or np.any(w < 0):
        raise ValueError('Expected a finite nonnegative person-by-rule matrix.')
    union = w.max(axis=1) if w.shape[1] else np.zeros(len(y))
    positive = float(union[y == 1].mean()) if np.any(y == 1) else float('nan')
    negative = float(union[y == 0].mean()) if np.any(y == 0) else float('nan')
    total = float(w.sum())
    mass = float(union.sum())
    squared = float(union @ union)
    return {'positive_coverage': positive, 'negative_coverage': negative,
            'balanced_coverage': (positive + negative) / 2, 'union_N': int(np.count_nonzero(union)),
            'union_M': mass, 'union_n_eff': mass * mass / squared if squared else 0.,
            'total_rule_M': total, 'redundant_M': total - mass,
            'redundancy_fraction': (total - mass) / total if total else 0.}


def prefix_curve(weights, y, valid, max_k=MAX_K, strengths=None):
    weights = np.asarray(weights, float)
    valid = np.asarray(valid, bool)
    strengths = np.asarray(valid, float) if strengths is None else np.asarray(strengths, float)
    if weights.shape[1] != len(valid) or strengths.shape != valid.shape:
        raise ValueError('Rules, validity and strength must have the same order.')
    rows = []
    for k in range(max_k + 1):
        actual = min(k, weights.shape[1])
        w = weights[:, :actual]
        good = valid[:actual]
        raw = coverage_metrics(w, y)
        effective = coverage_metrics(w[:, good], y)
        association = coverage_metrics(w * strengths[None, :actual], y)
        rows.append({'K': k, 'actual_rules': actual, 'effective_rules': int(good.sum()),
                     **raw, **{f'effective_{key}': val for key, val in effective.items()},
                     'association_balanced_coverage': association['balanced_coverage'],
                     'association_positive_coverage': association['positive_coverage'],
                     'association_negative_coverage': association['negative_coverage']})
    return rows


def choose_budget(coverage_curves, association_curves, fraction=.95):
    """Smallest prefix meeting both retention targets, with equal inner-fold weight."""
    c = np.asarray(coverage_curves, float)
    a = np.asarray(association_curves, float)
    if c.ndim != 2 or c.shape != a.shape or not np.isfinite(c).all() or not np.isfinite(a).all():
        raise ValueError('Finite aligned fold-by-K curves are required.')
    if not 0 < fraction <= 1 or np.any(c < 0) or np.any(a < 0):
        raise ValueError('Invalid retention fraction or negative coverage.')
    c, a = c.mean(axis=0), a.mean(axis=0)
    if c.max() == 0 and a.max() == 0:
        return 0
    eligible = (c >= fraction * c.max()) & (a >= fraction * a.max())
    if not eligible.any():
        raise ValueError('No prefix jointly reaches both retention targets.')
    return int(np.flatnonzero(eligible)[0])


def prefix_model(full_model, budgets):
    budgets = tuple(map(int, budgets))
    if len(budgets) != 2 or min(budgets) < 0:
        raise ValueError('Provide nonnegative budgets in TASKS order.')
    rules = tuple(full_model.rules[p][:budgets[p]] for p in range(2))
    weights = tuple(full_model.rule_weights[p][:, :budgets[p]].copy() for p in range(2))
    thresholds = np.zeros(2, dtype=float)
    config = {**full_model.config, 'version': VERSION, 'K': max(budgets), 'K_by_task': dict(zip(TASKS, budgets)),
              'actual_K_by_task': {TASKS[p]: len(rules[p]) for p in range(2)},
              'threshold_semantics': 'zero_contrast_with_1e-12_equal_band',
              'score_semantics': 'centroid_minus_same_activation_prior_counterfactual',
              'budget_selection': 'smallest_J_prefix_reaching_both_balanced_coverage_and_association_retention',
              'candidate_pool_model_hash': full_model.model_hash}
    h = hashlib.sha256(json.dumps(config, sort_keys=True).encode())
    h.update(full_model.model_hash.encode())
    h.update(thresholds.tobytes())
    for array in (*weights, thresholds):
        array.setflags(write=False)
    return replace(full_model, rules=rules, rule_weights=weights, thresholds=thresholds,
                   config=config, model_hash=h.hexdigest(), version=VERSION)


def predict_with_reference(model, x, evidence=True):
    """Exact raw Mamdani output plus an activation-matched neutral reference."""
    result = predict_exact(model, x, evidence=evidence)
    n = len(result['scores'])
    max_activation = np.column_stack([a.max(axis=1) if a.shape[1] else np.zeros(n)
                                      for a in result['activations']])
    neutral_heights = np.minimum(max_activation[:, :, None], output_memberships(model.prior)[None, :, :])
    neutral_y = output_from_heights(neutral_heights, model.output_grid)
    denominator = neutral_y.sum(axis=2)
    neutral_scores = np.divide((neutral_y * model.output_grid).sum(axis=2), denominator,
                               out=np.broadcast_to(mapped_prior_scores(model), (n, 2)).copy(), where=denominator > 0)
    result.update(neutral_scores=neutral_scores, neutral_Y=neutral_y,
                  contrast=result['scores'] - neutral_scores)
    return result


def _weights(model, x, rules):
    matches = model.vocabulary.memberships(x)
    return np.column_stack([np.minimum.reduce([matches[j][:, t] for j, t in r.antecedent]) for r in rules]) if rules else np.empty((len(x), 0))


def _evaluate(model, x, y, max_k=MAX_K):
    result = []
    for p in range(2):
        rules = model.rules[p][:max_k]
        w = _weights(model, x, rules)
        stats = [rule_statistics(w[:, j], y[:, p]) for j in range(len(rules))]
        valid = np.array([valid_summary(r.delta, stat) for r, stat in zip(rules, stats)], bool)
        strength = np.array([summary_strength(r.delta, stat) for r, stat in zip(rules, stats)], float)
        curve = prefix_curve(w, y[:, p], valid, max_k, strength)
        for row in curve:
            selected = stats[:row['actual_rules']]
            row['support_pass_fraction'] = float(np.mean([s['support_pass'] for s in selected])) if selected else float('nan')
            row['direction_reproduction'] = float(np.mean([reproduced_direction(r.delta, s['delta']) for r, s in zip(rules, selected)])) if selected else float('nan')
            row['mean_abs_test_delta'] = float(np.nanmean([abs(s['delta']) for s in selected])) if selected else float('nan')
            row['mean_abs_q_drift'] = float(np.nanmean([abs(r.q - s['q']) for r, s in zip(rules, selected)])) if selected else float('nan')
            row['total_antecedents'] = sum(len(r.antecedent) for r in rules[:row['actual_rules']])
            row['distinct_used_terms'] = len({jt for r in rules[:row['actual_rules']] for jt in r.antecedent})
        result.append({'rules': rules, 'weights': w, 'stats': stats, 'valid': valid, 'strengths': strength, 'curve': curve})
    return result


def _rule_rows(model, evaluations, metadata, budgets=None):
    rows = []
    for p, ev in enumerate(evaluations):
        for j, (rule, stat) in enumerate(zip(ev['rules'], ev['stats'])):
            train = rule_statistics(model.rule_weights[p][:, j], model.train_y[:, p])
            rows.append({**metadata, 'task': TASKS[p], 'rank': j + 1,
                         'antecedent': json.dumps([(FEATURES[f], model.vocabulary.term_names[f][t]) for f, t in rule.antecedent]),
                         'antecedent_length': len(rule.antecedent), 'J': rule.J, 'q_smooth': rule.q_smooth,
                         **{f'train_{k}': v for k, v in train.items()}, **{f'test_{k}': v for k, v in stat.items()},
                         'direction_reproduced': reproduced_direction(rule.delta, stat['delta']),
                         'effective_summary': bool(ev['valid'][j]), 'reproduced_effect_strength': float(ev['strengths'][j]),
                         'selected_main': None if budgets is None else j < budgets[p],
                         'candidate_pool_model_hash': model.model_hash, 'train_ids_hash': model.train_ids_hash})
    return rows


def _parent_rows(model, x, y, evaluations, metadata, budgets):
    rows = []
    train_matches = model.vocabulary.memberships(model.train_x)
    test_matches = model.vocabulary.memberships(x)
    for p, ev in enumerate(evaluations):
        for j, (rule, child_test) in enumerate(zip(ev['rules'], ev['stats'])):
            if len(rule.antecedent) != 2:
                continue
            for field, term in rule.antecedent:
                train = rule_statistics(train_matches[field][:, term], model.train_y[:, p])
                test = rule_statistics(test_matches[field][:, term], y[:, p])
                rows.append({**metadata, 'task': TASKS[p], 'child_rank': j + 1, 'selected_main': j < budgets[p],
                             'child': json.dumps([(FEATURES[f], model.vocabulary.term_names[f][t]) for f, t in rule.antecedent]),
                             'parent': json.dumps([(FEATURES[field], model.vocabulary.term_names[field][term])]),
                             **{f'parent_train_{k}': v for k, v in train.items()},
                             **{f'parent_test_{k}': v for k, v in test.items()},
                             'train_child_minus_parent_q': rule.q - train['q'],
                             'test_child_minus_parent_q': child_test['q'] - test['q'],
                             'train_abs_delta_increment': abs(rule.delta) - abs(train['delta']),
                             'test_abs_delta_increment': abs(child_test['delta']) - abs(test['delta']),
                             'test_mass_retained_from_parent': child_test['M'] / test['M'] if test['M'] else float('nan')})
    return rows


def _check_time(start, limit):
    if time.monotonic() - start > limit:
        raise TimeoutError(f'Run exceeded the declared {limit}-second limit; partial evidence is preserved.')


def _validate_splits(dataset, splits):
    if not np.array_equal(dataset.ids, splits.person_id.to_numpy()):
        raise ValueError('Split rows are not aligned with the verified person dataset.')
    if set(splits.outer_fold) != set(range(5)):
        raise ValueError('Exactly five registered outer folds are required.')
    for f in range(5):
        train = splits.outer_fold.to_numpy() != f
        values = splits[f'inner_fold_outer_{f}'].to_numpy()
        if set(values[train]) != {0, 1, 2} or np.any(values[~train] != -1):
            raise ValueError('Inner folds must belong exclusively to the outer training cohort.')


def run_study(root, protocol, max_seconds=900):
    root = Path(root).resolve()
    protocol = Path(protocol)
    if not protocol.is_absolute():
        protocol = root / protocol
    if not protocol.is_file():
        raise FileNotFoundError('A saved protocol is required before running.')
    dataset = load_dataset(root / 'data/raw/optima.dat')
    splits = pd.read_csv(root / 'data/splits.csv')
    _validate_splits(dataset, splits)
    source_paths = [Path(__file__), root / 'tests/test_budget.py', *sorted((root / 'empirical').glob('*.py'))]
    identity = {'version': VERSION, 'protocol': str(protocol.relative_to(root)), 'protocol_sha256': _sha(protocol),
                'source_sha256': {str(p.relative_to(root)): _sha(p) for p in source_paths},
                'data_sha256': dataset.source_hash, 'splits_sha256': _sha(root / 'data/splits.csv'),
                'person_ids_hash': hash_ids(dataset.ids), 'n_people': len(dataset.ids),
                'positive_counts': dict(zip(TASKS, map(int, dataset.y.sum(axis=0)))),
                'representations': {r: attitude_embedding(r).tolist() for r in REPRESENTATIONS},
                'distance_terms': 3, 'K_grid': list(range(MAX_K + 1)), 'retentions': RETENTIONS,
                'primary_retention': .95, 'max_seconds': max_seconds, 'bootstrap': BOOTSTRAPS,
                'bootstrap_scope': 'paired_people_within_outer_folds_fixed_training_models_and_K_recomputed_test_support_and_directions',
                'sign_tolerance': SIGN_TOLERANCE, 'data_split_seed': 20261210, 'bootstrap_seed': SEED,
                'score_semantics': 'centroid_minus_same_activation_prior_counterfactual',
                'python': platform.python_version(),
                'numpy': np.__version__, 'pandas': pd.__version__, 'sklearn': sklearn.__version__,
                'no_llm': True, 'exploratory_reuse_of_optima': True}
    out = root / 'results/rq1'
    reserve_run(out, identity)
    start = time.monotonic()
    inner_rows, inner_rules, outer_rows, selections, rule_rows, parent_rows = [], [], [], [], [], []
    predictions, ap_rows, capacities, dictionaries, selected_rows = [], [], [], [], []
    caches = {}
    try:
        for f in range(5):
            outer = splits.outer_fold.to_numpy()
            tr, te = np.flatnonzero(outer != f), np.flatnonzero(outer == f)
            for rep in REPRESENTATIONS:
                _check_time(start, max_seconds)
                inner_models, inner_evals = [], []
                for j in range(3):
                    inner = splits[f'inner_fold_outer_{f}'].to_numpy()
                    itr, va = tr[inner[tr] != j], tr[inner[tr] == j]
                    assert not set(dataset.ids[itr]) & set(dataset.ids[va])
                    full, stats = fit_exploratory(dataset.x[itr], dataset.y[itr], dataset.ids[itr], rep, 3, 10000,
                                                  f'{f}/inner_{j}', validation_ids=dataset.ids[va])
                    evs = _evaluate(full, dataset.x[va], dataset.y[va])
                    inner_models.append(full)
                    inner_evals.append(evs)
                    meta = {'representation': rep, 'outer_fold': f, 'inner_fold': j,
                            'train_n': len(itr), 'validation_n': len(va), 'train_ids_hash': full.train_ids_hash,
                            'validation_ids_hash': hash_ids(dataset.ids[va])}
                    capacities.append({**meta, 'stage': 'inner', **stats})
                    inner_rules.extend(_rule_rows(full, evs, meta))
                    for p, ev in enumerate(evs):
                        inner_rows.extend({**meta, 'task': TASKS[p], **row} for row in ev['curve'])
                chosen = {}
                for fraction in RETENTIONS:
                    chosen[fraction] = []
                    for p, task in enumerate(TASKS):
                        cc = np.array([[r['effective_balanced_coverage'] for r in ev[p]['curve']] for ev in inner_evals])
                        aa = np.array([[r['association_balanced_coverage'] for r in ev[p]['curve']] for ev in inner_evals])
                        k = choose_budget(cc, aa, fraction)
                        chosen[fraction].append(k)
                        selections.append({'representation': rep, 'outer_fold': f, 'task': task, 'retention': fraction,
                                           'K': k, 'primary': fraction == .95, 'inner_max_Cb': float(cc.mean(axis=0).max()),
                                           'inner_max_Ab': float(aa.mean(axis=0).max()),
                                           'inner_selected_Cb': float(cc.mean(axis=0)[k]),
                                           'inner_selected_Ab': float(aa.mean(axis=0)[k]),
                                           'outer_train_ids_hash': hash_ids(dataset.ids[tr])})
                main_k = chosen[.95]
                for j, full in enumerate(inner_models):
                    save_model(prefix_model(full, main_k), out / f'models/{rep}/outer_{f}_inner_{j}.pkl')
                full, stats = fit_exploratory(dataset.x[tr], dataset.y[tr], dataset.ids[tr], rep, 3, 10000,
                                              str(f), validation_ids=dataset.ids[te])
                model = prefix_model(full, main_k)
                save_model(model, out / f'models/{rep}/outer_{f}.pkl')
                evs = _evaluate(full, dataset.x[te], dataset.y[te])
                meta = {'representation': rep, 'outer_fold': f, 'train_n': len(tr), 'test_n': len(te),
                        'train_ids_hash': full.train_ids_hash, 'test_ids_hash': hash_ids(dataset.ids[te])}
                capacities.append({**meta, 'stage': 'outer', **stats})
                dictionaries.append({'representation': rep, 'outer_fold': f,
                                     'centers': [a.tolist() for a in model.vocabulary.centers],
                                     'term_names': model.vocabulary.term_names, 'model_hash': model.model_hash,
                                     'K_by_task': dict(zip(TASKS, main_k)), 'thresholds': model.thresholds.tolist()})
                rule_rows.extend(_rule_rows(full, evs, meta, main_k))
                parent_rows.extend(_parent_rows(full, dataset.x[te], dataset.y[te], evs, meta, main_k))
                prediction = predict_with_reference(model, dataset.x[te], evidence=True)
                for p, ev in enumerate(evs):
                    for row in ev['curve']:
                        previous = ev['curve'][max(0, row['K'] - 1)]
                        outer_rows.append({**meta, 'task': TASKS[p], **row,
                                           'marginal_raw_balanced_coverage': row['balanced_coverage'] - previous['balanced_coverage'],
                                           'marginal_effective_balanced_coverage': row['effective_balanced_coverage'] - previous['effective_balanced_coverage'],
                                           'marginal_association_coverage': row['association_balanced_coverage'] - previous['association_balanced_coverage']})
                    for fraction in RETENTIONS:
                        selected_rows.append({**meta, 'task': TASKS[p], 'retention': fraction,
                                              'primary': fraction == .95, **ev['curve'][chosen[fraction][p]]})
                    k = main_k[p]
                    caches[(rep, f, p)] = {'weights': ev['weights'][:, :k], 'y': dataset.y[te, p],
                                           'train_delta': np.array([r.delta for r in ev['rules'][:k]])}
                    for local, i in enumerate(te):
                        difference = float(prediction['contrast'][local, p])
                        predictions.append({**meta, 'task': TASKS[p], 'person_id': int(dataset.ids[i]),
                                            'y': int(dataset.y[i, p]), 'score': float(prediction['scores'][local, p]),
                                            'neutral_reference': float(prediction['neutral_scores'][local, p]), 'contrast': difference,
                                            'relative_score_state': 'above' if difference > SIGN_TOLERANCE else 'below' if difference < -SIGN_TOLERANCE else 'equal',
                                            'fallback': bool(prediction['fallback'][local, p]),
                                            'supported': bool(prediction['supported'][local, p]), 'K': k,
                                            'actual_rules': len(model.rules[p]), 'model_hash': model.model_hash})
                    ap_rows.append({**meta, 'task': TASKS[p], 'AP': float(average_precision_score(dataset.y[te, p], prediction['scores'][:, p])),
                                    'n': len(te), 'positive_count': int(dataset.y[te, p].sum())})
                archive = {'person_ids': dataset.ids[te], 'y': dataset.y[te], 'selected_K': np.array(main_k),
                           'model_hash': np.array(model.model_hash)}
                for p, task in enumerate(TASKS):
                    archive.update({f'weights_{task}': evs[p]['weights'], f'train_delta_{task}': np.array([r.delta for r in evs[p]['rules']]),
                                    f'valid_{task}': evs[p]['valid'], f'strength_{task}': evs[p]['strengths']})
                path = out / f'memberships/{rep}/outer_{f}.npz'
                path.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(path, **archive)
                print(f'RQ1 outer={f} representation={rep} selected K={main_k}', flush=True)
        tables = {'inner_budget_curve': inner_rows, 'inner_rules': inner_rules, 'budget_selection': selections,
                  'outer_budget_curve': outer_rows, 'rules': rule_rows, 'parent_increments': parent_rows,
                  'person_predictions': predictions, 'candidate_capacity': capacities, 'selected_outer_summary': selected_rows}
        for name, rows in tables.items():
            pd.DataFrame(rows).to_csv(out / f'{name}.csv', index=False)
        _json(out / 'dictionaries.json', dictionaries)
        frame = pd.DataFrame(predictions)
        for (rep, task), group in frame.groupby(['representation', 'task'], sort=True):
            ap_rows.append({'representation': rep, 'task': task, 'outer_fold': 'pooled',
                            'n': len(group), 'positive_count': int(group.y.sum()),
                            'AP': float(average_precision_score(group.y, group.score))})
        pd.DataFrame(ap_rows).to_csv(out / 'auxiliary_ap.csv', index=False)
        bootstrap_summaries(caches, out, start, max_seconds)
        _check_time(start, max_seconds)
        _json(out / 'validation.json', {'person_predictions': len(predictions), 'unique_people_per_representation_task':
              {f'{rep}/{task}': int(len(g)) for (rep, task), g in frame.groupby(['representation', 'task'])},
              'all_people_once_per_representation_task': bool(frame.groupby(['representation', 'task', 'person_id']).size().eq(1).all()),
              'outer_models': 15, 'inner_models': 45, 'K_selection_uses_only_inner_curves': True,
              'thresholds_are_zero_same_activation_prior_contrasts': True, 'no_classification_threshold_tuning': True,
              'raw_memberships_saved': True})
        _json(out / 'completion.json', {'status': 'complete', 'version': VERSION, 'seconds': time.monotonic() - start,
                                       'freeze_sha256': _sha(out / 'freeze.json'), 'source_sha256': _sha(Path(__file__))})
    except Exception as exc:
        _json(out / 'failure.json', {'error': type(exc).__name__, 'message': str(exc), 'seconds': time.monotonic() - start})
        raise
    return out


def bootstrap_batch(weights, y, train_delta, counts):
    """Recompute validation evidence and association under person multiplicities."""
    w, y, delta0, counts = map(np.asarray, (weights, y, train_delta, counts))
    counts = counts.astype(float)
    if w.ndim != 2 or counts.ndim != 2 or w.shape[0] != len(y) or counts.shape[1] != len(y) or len(delta0) != w.shape[1]:
        raise ValueError('Misaligned person bootstrap arrays.')
    positives = counts @ y
    negatives = counts @ (1 - y)
    n = positives + negatives
    prior = np.divide(positives, n, out=np.zeros_like(n), where=n > 0)
    mass = counts @ w
    squared = counts @ (w * w)
    effective_n = np.divide(mass * mass, squared, out=np.zeros_like(mass), where=squared > 0)
    support_n = counts @ (w > 0)
    q = np.divide(counts @ (w * y[:, None]), mass, out=np.zeros_like(mass), where=mass > 0)
    delta = q - prior[:, None]
    valid = ((support_n >= 30) & (mass >= 15) & (effective_n >= 30)
             & (np.abs(delta) > SIGN_TOLERANCE) & (np.abs(delta0)[None, :] > SIGN_TOLERANCE)
             & (np.sign(delta) == np.sign(delta0)[None, :]))
    strength = np.minimum(np.abs(delta), np.abs(delta0)[None, :]) * valid
    if w.shape[1]:
        raw = w.max(axis=1)
        effective = np.max(w[None, :, :] * valid[:, None, :], axis=2)
        associated = np.max(w[None, :, :] * strength[:, None, :], axis=2)
    else:
        raw = np.zeros(len(y))
        effective = associated = np.zeros_like(counts)

    def balanced(values):
        weighted = counts * values
        positive = np.divide(weighted @ y, positives, out=np.full(len(counts), np.nan), where=positives > 0)
        negative = np.divide(weighted @ (1 - y), negatives, out=np.full(len(counts), np.nan), where=negatives > 0)
        return (positive + negative) / 2

    total = counts @ w.sum(axis=1)
    union_mass = counts @ raw
    redundancy = np.divide(total - union_mass, total, out=np.zeros_like(total), where=total > 0)
    return {'raw_Cb': balanced(raw), 'Cb': balanced(effective), 'Ab': balanced(associated),
            'redundancy_fraction': redundancy}


def bootstrap_summaries(caches, out, start, max_seconds):
    """Equal-fold point estimates; folds are strata, never independent replicates."""
    metrics = ('raw_Cb', 'Cb', 'Ab', 'redundancy_fraction')
    points = {(rep, p): {m: 0. for m in metrics} for rep in REPRESENTATIONS for p in range(2)}
    draws = {(rep, p): {m: np.zeros(BOOTSTRAPS) for m in metrics} for rep in REPRESENTATIONS for p in range(2)}
    rng = np.random.default_rng(SEED)
    for f in range(5):
        n = len(caches[(REPRESENTATIONS[0], f, 0)]['y'])
        for rep in REPRESENTATIONS:
            for p in range(2):
                item = caches[(rep, f, p)]
                if not np.array_equal(item['y'], caches[(REPRESENTATIONS[0], f, p)]['y']):
                    raise AssertionError('Paired bootstrap requires identical person order and outcomes.')
                value = bootstrap_batch(item['weights'], item['y'], item['train_delta'], np.ones((1, n)))
                for m in metrics:
                    points[(rep, p)][m] += float(value[m][0]) / 5
        for first in range(0, BOOTSTRAPS, 50):
            _check_time(start, max_seconds)
            size = min(50, BOOTSTRAPS - first)
            counts = rng.multinomial(n, np.full(n, 1 / n), size=size)
            for rep in REPRESENTATIONS:
                for p in range(2):
                    item = caches[(rep, f, p)]
                    values = bootstrap_batch(item['weights'], item['y'], item['train_delta'], counts)
                    for m in metrics:
                        draws[(rep, p)][m][first:first + size] += values[m] / 5
        print(f'RQ1 paired person bootstrap outer stratum {f} complete.', flush=True)
    rows, comparisons = [], []
    metadata = {'n_bootstrap': BOOTSTRAPS, 'unit': 'person_within_outer_fold',
                'estimator': 'equal_weight_mean_of_five_fold_metrics',
                'uncertainty_scope': 'conditional_on_frozen_training_models_and_selected_K;test_support_and_direction_recomputed',
                'exploratory': True, 'interval': 'nominal_95_percent_percentile_no_multiplicity_adjustment'}
    for rep in REPRESENTATIONS:
        for p, task in enumerate(TASKS):
            for m in metrics:
                values = draws[(rep, p)][m]
                finite = values[np.isfinite(values)]
                rows.append({**metadata, 'representation': rep, 'task': task, 'metric': m,
                             'estimate': points[(rep, p)][m], 'low': float(np.quantile(finite, .025)),
                             'high': float(np.quantile(finite, .975)), 'valid_draws': len(finite)})
    for left, right in (('C', 'B'), ('E', 'C')):
        for p, task in enumerate(TASKS):
            for m in metrics:
                values = draws[(left, p)][m] - draws[(right, p)][m]
                finite = values[np.isfinite(values)]
                comparisons.append({**metadata, 'contrast': f'{left}-{right}', 'task': task, 'metric': m,
                                    'estimate': points[(left, p)][m] - points[(right, p)][m],
                                    'low': float(np.quantile(finite, .025)), 'high': float(np.quantile(finite, .975)),
                                    'valid_draws': len(finite)})
    pd.DataFrame(rows).to_csv(out / 'selected_summary_ci.csv', index=False)
    pd.DataFrame(comparisons).to_csv(out / 'paired_summary_comparisons.csv', index=False)
    np.savez_compressed(out / 'bootstrap_draws.npz', **{f'{rep}_{TASKS[p]}_{m}': draws[(rep, p)][m]
                                                     for rep in REPRESENTATIONS for p in range(2) for m in metrics})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path('.'))
    parser.add_argument('--protocol', type=Path, default=Path('PROTOCOL.md'))
    parser.add_argument('--max-seconds', type=int, default=900)
    args = parser.parse_args(argv)
    print(run_study(args.root, args.protocol, args.max_seconds))


if __name__ == '__main__':
    main()
