"""Finite truthful categorical clarification of frozen Mamdani knowledge.

Distance is initially exact. Question selection sees only the current sets,
the frozen model and training answer frequencies, never this person's hidden
answers or labels. Certificates enumerate all compatible original inputs.
"""
from __future__ import annotations

import argparse
from collections import OrderedDict
from dataclasses import dataclass
from functools import lru_cache
import gzip
import hashlib
from itertools import permutations, product
import json
from pathlib import Path
import shutil
import signal
import time

import numpy as np
import pandas as pd

from connected.budget import predict_with_reference
from empirical.data import load_dataset, hash_ids
from empirical.inference import mapped_prior_scores
from empirical.rule_learning import load_model
from empirical.vocabulary import FEATURES, TASKS

VERSION = 'connected-replay-v1.0'
SIGN_TOL = 1e-12
DEFINITE = ('below_reference', 'at_reference', 'above_reference')
STRATEGIES = ('full_exact', 'fixed_exact', 'fixed_mixed', 'adaptive_exact', 'adaptive_mixed')


@dataclass(frozen=True)
class Question:
    field: int
    precision: str


class CategoricalSpace:
    sizes = (3, 5, 5, 5)
    initial = (7, 31, 31, 31)

    def __init__(self):
        self.worlds = np.array(list(product(range(1, 4), range(1, 6), range(1, 6), range(1, 6))), dtype=np.int8)
        self.bits = 1 << (self.worlds.astype(int) - 1)

    @lru_cache(maxsize=2560)
    def compatible(self, state):
        return np.flatnonzero(np.all(self.bits & np.asarray(state)[None, :], axis=1))

    def values(self, state, field):
        return [v for v in range(1, self.sizes[field - 1] + 1) if state[field - 1] & (1 << (v - 1))]

    def questions(self, state, mixed):
        result = []
        for j, mask in enumerate(state):
            if mask.bit_count() > 1:
                if mixed and mask == self.initial[j]: result.append(Question(j + 1, 'coarse'))
                result.append(Question(j + 1, 'exact'))
        return result

    def outcomes(self, state, question):
        if question not in self.questions(state, True): raise ValueError('Illegal or redundant question')
        if question.precision == 'exact':
            masks = [1 << (v - 1) for v in self.values(state, question.field)]
        else:
            masks = [1, 6] if question.field == 1 else [3, 4, 24]
        states = []
        for mask in masks:
            new = list(state); new[question.field - 1] = mask; states.append(tuple(new))
        return states

    def reveal(self, state, question, original_answer):
        if int(original_answer) not in self.values(state, question.field):
            raise ValueError('Original reply is excluded by the current visible state')
        bit = 1 << (int(original_answer) - 1)
        return next(s for s in self.outcomes(state, question) if s[question.field - 1] & bit)

    def complete(self, answers):
        return tuple(1 << (int(v) - 1) for v in answers)

    def levels(self, state):
        return [0 if mask == full else (2 if mask.bit_count() == 1 else 1) for mask, full in zip(state, self.initial)]

    def disclosure_bits(self, state):
        return float(sum(np.log2(size / mask.bit_count()) for size, mask in zip(self.sizes, state)))


SPACE = CategoricalSpace()


class AnswerFrequency:
    """One joint training distribution shared by coarse and exact questions."""
    def __init__(self, training_categories):
        x = np.asarray(training_categories, int)
        index = (x[:, 0] - 1) * 125 + (x[:, 1] - 1) * 25 + (x[:, 2] - 1) * 5 + x[:, 3] - 1
        if np.any(index < 0) or np.any(index >= 375): raise ValueError('Invalid original category')
        self.counts = np.bincount(index, minlength=375)

    @lru_cache(maxsize=16384)
    def probabilities(self, state, question):
        children = SPACE.outcomes(state, question); idx = SPACE.compatible(state)
        total = int(self.counts[idx].sum()); fallback = total == 0
        if total:
            masses = np.array([self.counts[SPACE.compatible(s)].sum() for s in children], float)
        else:
            masses = np.array([len(SPACE.compatible(s)) for s in children], float)
        probabilities = masses / masses.sum()
        return {'children': children, 'probabilities': probabilities.tolist(), 'training_count': total,
                'fallback': fallback, 'fallback_kind': 'uniform_compatible_original_completions' if fallback else None}


def classify_completions(contrast, supported, out_of_domain=False):
    d = np.asarray(contrast, float); support = np.asarray(supported, bool)
    codes = np.where(d > SIGN_TOL, 1, np.where(d < -SIGN_TOL, -1, 0))
    unsupported = 1 - support.mean(axis=0); statuses = []; polarity = []; varies = []
    for p in range(2):
        seen = set(codes[support[:, p], p].tolist())
        polarity.append(-1 in seen and 1 in seen); varies.append(len(seen) > 1)
        if out_of_domain or not support[:, p].all(): statuses.append('insufficient')
        elif len(seen) == 1: statuses.append(DEFINITE[next(iter(seen)) + 1])
        else: statuses.append('ambiguous')
    resolved = [s in DEFINITE for s in statuses]
    stop = bool(out_of_domain or all(resolved) or all(r or u == 1 for r, u in zip(resolved, unsupported)))
    reason = ('out_of_domain_fixed_distance' if out_of_domain else
              ('all_targets_decided' if all(resolved) else ('all_remaining_targets_unsupported' if stop else None)))
    return {'statuses': statuses, 'unsupported_fraction': unsupported.tolist(), 'polarity_ambiguity': polarity,
            'supported_code_varies': varies, 'stop': stop, 'stop_reason': reason,
            'uncertainty': int(sum(not r for r in resolved))}


class CompletionBatch:
    def __init__(self, model, distance, deduplicate=True):
        self.model = model; self.distance = float(distance); self.space = SPACE; self.cache = {}
        x = np.column_stack([np.full(375, self.distance), SPACE.worlds])
        matches = model.vocabulary.memberships(x)
        aa = [np.column_stack([np.minimum.reduce([matches[j][:, t] for j, t in rule.antecedent]) for rule in rr])
              if rr else np.empty((375, 0)) for rr in model.rules]
        joint = np.column_stack(aa)
        if deduplicate:
            if joint.shape[1]: _, first, inverse = np.unique(joint, axis=0, return_index=True, return_inverse=True)
            else: first, inverse = np.array([0]), np.zeros(375, int)
        else: first, inverse = np.arange(375), np.arange(375)
        # Reuse the same public point engine and counterfactual implementation.
        self.unique = predict_with_reference(model, x[first], evidence=True)
        self.inverse = inverse; self.unique_count = len(first)
        self.points = {key: self.unique[key][inverse] for key in
                       ('scores', 'neutral_scores', 'contrast', 'N', 'M', 'n_eff', 'supported', 'fallback')}
        self.out_of_domain = bool(np.any(self.unique['out_of_domain']))

    def assess(self, state):
        if state in self.cache: return self.cache[state]
        idx = SPACE.compatible(state)
        if not len(idx): raise ValueError('Empty compatible state')
        result = classify_completions(self.points['contrast'][idx], self.points['supported'][idx], self.out_of_domain)
        result['completion_count'] = len(idx)
        result['contrast_ranges'] = np.column_stack([self.points['contrast'][idx].min(axis=0), self.points['contrast'][idx].max(axis=0)]).tolist()
        result['actual_score_ranges'] = np.column_stack([self.points['scores'][idx].min(axis=0), self.points['scores'][idx].max(axis=0)]).tolist()
        result['reference_score_ranges'] = np.column_stack([self.points['neutral_scores'][idx].min(axis=0), self.points['neutral_scores'][idx].max(axis=0)]).tolist()
        result['evidence'] = {'N': self.points['N'][idx].min(axis=0).tolist(),
                              'M': self.points['M'][idx].min(axis=0).tolist(),
                              'n_eff': self.points['n_eff'][idx].min(axis=0).tolist(),
                              'ranges': {key: np.column_stack([self.points[key][idx].min(axis=0), self.points[key][idx].max(axis=0)]).tolist()
                                         for key in ('N', 'M', 'n_eff')},
                              'supported_all': (self.points['supported'][idx].all(axis=0) & ~np.bool_(self.out_of_domain)).tolist(),
                              'evidence_only_supported_all': self.points['supported'][idx].all(axis=0).tolist(),
                              'supported_any': self.points['supported'][idx].any(axis=0).tolist(),
                              'unsupported_fraction': result['unsupported_fraction'],
                              'fallback_fraction': self.points['fallback'][idx].mean(axis=0).tolist()}
        self.cache[state] = result
        return result

    def output(self, state):
        result = self.assess(state)
        if 'output' not in result:
            used = np.unique(self.inverse[SPACE.compatible(state)])
            yy = self.unique['Y'][used].max(axis=0); neutral = self.unique['neutral_Y'][used].max(axis=0)
            den = yy.sum(axis=1); nden = neutral.sum(axis=1); prior = mapped_prior_scores(self.model)
            score = np.divide((yy * self.model.output_grid).sum(axis=1), den, out=prior.copy(), where=den > 0)
            ref = np.divide((neutral * self.model.output_grid).sum(axis=1), nden, out=prior.copy(), where=nden > 0)
            result['output'] = {'Y': yy.tolist(), 'scores': [float(v) if z else None for v, z in zip(score, den)],
                                'reference_scores': [float(v) if z else None for v, z in zip(ref, nden)],
                                'engine_scores': score.tolist(), 'engine_reference_scores': ref.tolist(),
                                'contrast_scores': (score - ref).tolist(),
                                'empty_output': (den == 0).tolist(),
                                'active_rule_ids': [[f'{TASKS[p]}:{j}' for j, active in enumerate(self.unique['activations'][p][used].max(axis=0)) if active > 0]
                                                    if len(self.model.rules[p]) else [] for p in range(2)]}
        return result['output']


class ModelEngine:
    def __init__(self, model, cache_size=24):
        self.model = model; self.cache_size = cache_size; self.cache = OrderedDict()
        self.batches = 0; self.unique_evaluations = 0

    def get(self, distance):
        key = float(distance)
        if key in self.cache:
            self.cache.move_to_end(key); return self.cache[key]
        batch = CompletionBatch(self.model, key); self.batches += 1; self.unique_evaluations += batch.unique_count
        self.cache[key] = batch
        if len(self.cache) > self.cache_size: self.cache.popitem(last=False)
        return batch


def question_record(question, frequency, state, gain=None, disclosure=None):
    probabilities = frequency.probabilities(state, question)
    return {'field': FEATURES[question.field], 'field_index': question.field, 'precision': question.precision, 'cost': 1,
            'expected_gain': gain, 'expected_disclosure_bits': disclosure,
            'training_condition_count': probabilities['training_count'], 'uniform_fallback': probabilities['fallback'],
            'fallback_kind': probabilities['fallback_kind'],
            'answer_probabilities': [{'allowed': SPACE.values(child, question.field), 'probability': p}
                                     for child, p in zip(probabilities['children'], probabilities['probabilities'])]}


def select_question(batch, state, frequency, mixed):
    current = batch.assess(state)
    if current['stop']: return None, None
    candidates = []
    for question in SPACE.questions(state, mixed):
        channel = frequency.probabilities(state, question)
        remaining = sum(prob * batch.assess(child)['uncertainty'] for child, prob in zip(channel['children'], channel['probabilities']) if prob > 0)
        disclosure = sum(prob * (SPACE.disclosure_bits(child) - SPACE.disclosure_bits(state))
                         for child, prob in zip(channel['children'], channel['probabilities']))
        candidates.append((question, current['uncertainty'] - remaining, disclosure))
    if not candidates: return None, None
    best_gain = max(v[1] for v in candidates)
    tied = [v for v in candidates if v[1] >= best_gain - 1e-12]
    min_disclosure = min(v[2] for v in tied)
    tied = [v for v in tied if v[2] <= min_disclosure + 1e-12]
    question, gain, disclosure = min(tied, key=lambda v: (v[0].precision != 'coarse', v[0].field))
    return question, question_record(question, frequency, state, float(gain), float(disclosure))


def plan_questions(order, mode):
    return ([Question(j, 'coarse') for j in order] if mode == 'coarse_then_exact' else []) + [Question(j, 'exact') for j in order]


def replay_person(batch, frequency, original_answers, strategy, order=(1, 2, 3, 4), mode='exact'):
    """Hidden answers are accessed only at reveal, after the query is fixed."""
    state = SPACE.initial; asked = 0; exact = 0; sequence = plan_questions(order, mode); position = 0; trace = []
    while True:
        status = batch.assess(state); question = None; record = None
        forced_full = strategy == 'full_exact'
        if (forced_full and asked < 4) or (not forced_full and not status['stop']):
            if strategy.startswith('adaptive'):
                question, record = select_question(batch, state, frequency, strategy == 'adaptive_mixed')
            else:
                while position < len(sequence):
                    proposed = sequence[position]; position += 1
                    if proposed in SPACE.questions(state, True): question = proposed; break
                if question is not None: record = question_record(question, frequency, state)
        trace.append({'state': state, 'questions': asked, 'exact_questions': exact,
                      'question': question, 'next_question': record})
        if question is None: break
        if asked >= 8: raise AssertionError('Finite truthful menu exceeded eight questions')
        # This is the only access to an unrevealed answer in the policy loop.
        answer = int(original_answers[question.field - 1])
        state = SPACE.reveal(state, question, answer); asked += 1; exact += question.precision == 'exact'
    return trace


def _json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')


def _sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def development_people(model):
    return sorted(range(len(model.train_ids)), key=lambda i: hashlib.sha256(f'connected-fixed-development-v1|{int(model.train_ids[i])}'.encode()).hexdigest())[:64]


def select_fixed_plans(engine, frequency):
    model = engine.model; selected = development_people(model)
    plans = [(order, mode) for order in permutations((1, 2, 3, 4)) for mode in ('exact', 'coarse_then_exact')]
    totals = np.zeros((len(plans), 3))
    for i in selected:
        batch = engine.get(model.train_x[i, 0]); answers = model.train_x[i, 1:]
        full = batch.assess(SPACE.complete(answers))['statuses']
        for j, (order, mode) in enumerate(plans):
            end = replay_person(batch, frequency, answers, 'fixed_mixed', order, mode)[-1]
            if batch.assess(end['state'])['statuses'] != full: raise AssertionError('Development plan changed full-information status')
            totals[j] += [end['questions'], SPACE.disclosure_bits(end['state']), end['exact_questions']]
    totals /= len(selected)
    rows = [{'plan_index': j, 'order': list(order), 'mode': mode, 'development_n': len(selected),
             'mean_questions': float(totals[j, 0]), 'mean_disclosure_bits': float(totals[j, 1]), 'mean_exact_questions': float(totals[j, 2])}
            for j, (order, mode) in enumerate(plans)]
    def choose(eligible):
        q = min(totals[j, 0] for j in eligible); eligible = [j for j in eligible if totals[j, 0] <= q + 1e-12]
        b = min(totals[j, 1] for j in eligible); eligible = [j for j in eligible if totals[j, 1] <= b + 1e-12]
        return min(eligible, key=lambda j: (totals[j, 2], plans[j][0], plans[j][1]))
    fixed = choose([j for j, (_, mode) in enumerate(plans) if mode == 'exact']); mixed = choose(list(range(len(plans))))
    for j, row in enumerate(rows): row.update(selected_fixed_exact=j == fixed, selected_fixed_mixed=j == mixed)
    return {'fixed_exact': plans[fixed], 'fixed_mixed': plans[mixed]}, rows, model.train_ids[selected].tolist()


def snapshot(batch, person_id, rep, fold, strategy, entry, stage):
    state = entry['state']; assessed = batch.assess(state); output = batch.output(state)
    known = {FEATURES[0]: {'exact': batch.distance, 'initially_known': True}}
    for field in range(1, 5): known[FEATURES[field]] = {'allowed': SPACE.values(state, field), 'level': SPACE.levels(state)[field - 1]}
    return {'schema_version': VERSION, 'source_kind': 'observed_view', 'person_id': int(person_id), 'rep': rep, 'fold': fold,
            'model_hash': batch.model.model_hash, 'strategy': strategy, 'stage': stage, 'snapshot_role': stage,
            'step': int(entry['questions']), 'known_state': known, 'next_question': entry['next_question'],
            'action': 'ask' if entry['question'] is not None else 'stop', 'statuses': assessed['statuses'],
            'ranges': assessed['contrast_ranges'], 'contrast_ranges': assessed['contrast_ranges'],
            'actual_score_ranges': assessed['actual_score_ranges'], 'reference_score_ranges': assessed['reference_score_ranges'],
            'evidence': assessed['evidence'], 'unsupported_fraction': assessed['unsupported_fraction'],
            'polarity_ambiguity': assessed['polarity_ambiguity'], 'supported_code_varies': assessed['supported_code_varies'],
            'completion_count': assessed['completion_count'], 'out_of_domain': batch.out_of_domain,
            'stop_reason': assessed['stop_reason'] if entry['question'] is None else None,
            'selected_rule_ids': [[f'{TASKS[p]}:{j}' for j in range(len(rr))] for p, rr in enumerate(batch.model.rules)],
            'questions': int(entry['questions']), 'exact_questions': int(entry['exact_questions']),
            'coarse_questions': int(entry['questions'] - entry['exact_questions']),
            'disclosure_levels': SPACE.levels(state), 'disclosure_level_sum': sum(SPACE.levels(state)),
            'disclosure_bits': SPACE.disclosure_bits(state),
            'score_semantics': 'actual_set_output_centroid; empty_output=null; engine_scores retain prior fallback',
            'contrast_semantics': 'same_activation_prior_counterfactual; only completion ranges certify statuses',
            'range_scope': 'all_compatible_original_categories_at_exact_known_distance',
            **output, 'actualY': output['Y']}


def _write(stream, record): stream.write(json.dumps(record, ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n')


def run_chunk(root, rep, fold, data, splits, identity):
    out = root / f'results/rq2/{rep}/outer_{fold}'; out.mkdir(parents=True, exist_ok=True)
    model_path = root / f'results/rq1/models/{rep}/outer_{fold}.pkl'; model = load_model(model_path)
    local_identity = {'global_identity': identity, 'model_file_sha256': _sha(model_path), 'model_hash': model.model_hash}
    if (out / 'completion.json').exists():
        if json.loads((out / 'freeze.json').read_text()) != local_identity: raise RuntimeError('Checkpoint identity changed')
        return json.loads((out / 'completion.json').read_text())
    with (out / 'freeze.json').open('x') as stream: json.dump(local_identity, stream, indent=2)
    started = time.monotonic(); indices = np.flatnonzero(splits.outer_fold.to_numpy() == fold)
    if set(data.ids[indices]) != set(model.validation_ids) or set(model.train_ids) & set(data.ids[indices]):
        raise AssertionError('Frozen outer model/test person isolation failed')
    engine = ModelEngine(model); frequency = AnswerFrequency(model.train_x[:, 1:])
    choices, plan_rows, development_ids = select_fixed_plans(engine, frequency)
    pd.DataFrame(plan_rows).to_csv(out / 'strategy_selection.csv', index=False)
    _json(out / 'development_sampling.json', {'ids': development_ids, 'ids_hash': hash_ids(development_ids),
                                             'selection': 'lowest SHA256 of connected-fixed-development-v1|person_id',
                                             'label_values_used_for_selection': False, 'exact_plan_count': 24, 'mixed_plan_count': 48})
    rows = []; ask_count = 0; initial_ask_count = 0; primary_count = 0; trajectory_count = 0; first_ask_count = 0
    with gzip.open(out / 'snapshots.jsonl.gz', 'wt', encoding='utf-8', compresslevel=1) as all_stream, \
         gzip.open(out / 'primary_snapshots.jsonl.gz', 'wt', encoding='utf-8', compresslevel=1) as primary, \
         gzip.open(out / 'first_ask_snapshots.jsonl.gz', 'wt', encoding='utf-8', compresslevel=1) as first_ask:
        for index in indices:
            person = int(data.ids[index]); batch = engine.get(data.x[index, 0]); answers = data.x[index, 1:]
            traces = {}
            for strategy in STRATEGIES:
                order, mode = choices.get(strategy, ((1, 2, 3, 4), 'exact'))
                traces[strategy] = replay_person(batch, frequency, answers, strategy, order, mode)
            initial = snapshot(batch, person, rep, fold, 'adaptive_mixed', traces['adaptive_mixed'][0], 'initial')
            _write(primary, initial); primary_count += 1; initial_ask_count += initial['action'] == 'ask'
            full = batch.assess(traces['full_exact'][-1]['state'])
            for strategy, trace in traces.items():
                got_first = False
                for step, entry in enumerate(trace):
                    stage = 'terminal' if step == len(trace) - 1 else ('initial' if step == 0 else 'intermediate')
                    snap = snapshot(batch, person, rep, fold, strategy, entry, stage)
                    _write(all_stream, snap); trajectory_count += 1; ask_count += snap['action'] == 'ask'
                    if snap['action'] == 'ask' and not got_first:
                        _write(first_ask, snap); got_first = True; first_ask_count += 1
                    if stage == 'terminal': _write(primary, snap); primary_count += 1
                end = trace[-1]; assessed = batch.assess(end['state'])
                if assessed['statuses'] != full['statuses']: raise AssertionError('Truthful terminal status differs from full-information reference')
                row = {'person_id': person, 'source_kind': 'observed_view', 'rep': rep, 'fold': fold, 'strategy': strategy,
                       'model_hash': model.model_hash, 'questions': end['questions'], 'exact_questions': end['exact_questions'],
                       'coarse_questions': end['questions'] - end['exact_questions'], 'disclosure_bits': SPACE.disclosure_bits(end['state']),
                       'disclosure_level_sum': sum(SPACE.levels(end['state'])), 'out_of_domain': batch.out_of_domain,
                       'uniform_fallback_questions': sum(bool(e['next_question']['uniform_fallback']) for e in trace if e['question'] is not None),
                       'all_targets_decided': all(s in DEFINITE for s in assessed['statuses']),
                       'terminal_full_status_agreement': assessed['statuses'] == full['statuses']}
                for p, task in enumerate(TASKS):
                    status = assessed['statuses'][p]; decided = status in DEFINITE
                    row.update({f'status_{task}': status, f'full_status_{task}': full['statuses'][p],
                                f'decided_{task}': decided, f'full_model_agreement_{task}': status == full['statuses'][p] if decided else None,
                                f'unsupported_fraction_{task}': assessed['unsupported_fraction'][p],
                                f'y_{task}': int(data.y[index, p]),
                                f'aux_label_agreement_{task}': (int(status == 'above_reference') == int(data.y[index, p])) if status in ('above_reference', 'below_reference') else None})
                rows.append(row)
    pd.DataFrame(rows).to_csv(out / 'person_results.csv', index=False)
    result = {'rep': rep, 'fold': fold, 'complete': True, 'n_people': len(indices), 'n_person_policy_rows': len(rows),
              'primary_snapshots': primary_count, 'trajectory_snapshots': trajectory_count, 'ask_state_count': ask_count,
              'initial_ask_state_count': initial_ask_count, 'first_ask_snapshots': first_ask_count,
              'completion_batches_computed': engine.batches, 'unique_activation_vectors_evaluated': engine.unique_evaluations,
              'elapsed_seconds': time.monotonic() - started}
    _json(out / 'completion.json', result)
    print(f'RQ2 {rep} outer {fold}: {len(indices)} people, {result["elapsed_seconds"]:.2f}s, {initial_ask_count} initial ask states', flush=True)
    return result


def summarize(root):
    out = root / 'results/rq2'; chunks = [out / rep / f'outer_{fold}' for rep in ('B', 'C', 'E') for fold in range(5)]
    if not all((path / 'completion.json').exists() for path in chunks): return False
    people = pd.concat([pd.read_csv(path / 'person_results.csv') for path in chunks], ignore_index=True)
    people.to_csv(out / 'person_results.csv', index=False); rows = []
    for (rep, strategy), group in people.groupby(['rep', 'strategy'], sort=False):
        if len(group) != 1522 or group.person_id.nunique() != 1522: raise AssertionError('Independent-person denominator changed')
        row = {'rep': rep, 'strategy': strategy, 'n_people': len(group), 'mean_questions': float(group.questions.mean()),
               'mean_exact_questions': float(group.exact_questions.mean()), 'mean_coarse_questions': float(group.coarse_questions.mean()),
               'mean_disclosure_bits': float(group.disclosure_bits.mean()), 'mean_disclosure_level_sum': float(group.disclosure_level_sum.mean()),
               'all_targets_decided_fraction': float(group.all_targets_decided.mean()), 'out_of_domain_n': int(group.out_of_domain.sum()),
               'uniform_fallback_questions': int(group.uniform_fallback_questions.sum()),
               'all_terminal_statuses_match_full': bool(group.terminal_full_status_agreement.all())}
        for task in TASKS:
            decided = group[f'decided_{task}'].to_numpy(bool)
            row[f'decided_fraction_{task}'] = float(decided.mean())
            row[f'decided_n_{task}'] = int(decided.sum())
            row[f'model_agreement_among_decided_{task}'] = float(group.loc[decided, f'full_model_agreement_{task}'].mean()) if decided.any() else None
            row[f'aux_label_agreement_on_directional_{task}'] = float(group[f'aux_label_agreement_{task}'].dropna().mean()) if group[f'aux_label_agreement_{task}'].notna().any() else None
            row[f'aux_directional_n_{task}'] = int(group[f'aux_label_agreement_{task}'].notna().sum())
            for status in (*DEFINITE, 'ambiguous', 'insufficient'): row[f'{status}_fraction_{task}'] = float((group[f'status_{task}'] == status).mean())
        rows.append(row)
    pd.DataFrame(rows).to_csv(out / 'summary.csv', index=False)
    comparisons = []
    for rep in ('B', 'C', 'E'):
        group = people[people.rep == rep]; indexed = {s: g.sort_values('person_id') for s, g in group.groupby('strategy')}
        rng = np.random.default_rng(20261211 + ord(rep)); counts = rng.multinomial(1522, np.full(1522, 1 / 1522), size=2000)
        for a, b in (('adaptive_exact', 'fixed_exact'), ('adaptive_mixed', 'fixed_mixed'), ('adaptive_mixed', 'adaptive_exact'), ('fixed_mixed', 'fixed_exact')):
            for metric in ('questions', 'exact_questions', 'disclosure_bits', 'disclosure_level_sum', 'all_targets_decided'):
                difference = indexed[a][metric].to_numpy(float) - indexed[b][metric].to_numpy(float)
                values = counts @ difference / 1522
                comparisons.append({'rep': rep, 'comparison': a + '-minus-' + b, 'metric': metric,
                                    'difference': float(difference.mean()), 'low': float(np.quantile(values, .025)),
                                    'high': float(np.quantile(values, .975)), 'n_people': 1522, 'replicates': 2000,
                                    'scope': 'conditional_on_frozen_models_and_development_selected_plans'})
    pd.DataFrame(comparisons).to_csv(out / 'paired_bootstrap.csv', index=False)
    for filename in ('snapshots.jsonl.gz', 'primary_snapshots.jsonl.gz', 'first_ask_snapshots.jsonl.gz'):
        temporary = out / (filename + '.tmp')
        with temporary.open('wb') as target:
            for chunk in chunks:
                with (chunk / filename).open('rb') as source: shutil.copyfileobj(source, target)
        temporary.replace(out / filename)
    completions = [json.loads((path / 'completion.json').read_text()) for path in chunks]
    _json(out / 'completion.json', {'complete': True, 'version': VERSION, 'representations': ['B', 'C', 'E'],
                                    'independent_people': 1522, 'person_rep_policy_rows': len(people), 'chunks': completions,
                                    'primary_snapshots': sum(v['primary_snapshots'] for v in completions),
                                    'ask_state_count': sum(v['ask_state_count'] for v in completions),
                                    'initial_ask_state_count': sum(v['initial_ask_state_count'] for v in completions),
                                    'chunk_elapsed_seconds_sum': sum(v['elapsed_seconds'] for v in completions), 'no_llm': True})
    return True


def profile(root):
    out = root / 'results/rq2'; out.mkdir(parents=True, exist_ok=True); records = []
    for rep in ('B', 'C', 'E'):
        model = load_model(root / f'results/rq1/models/{rep}/outer_0.pkl'); freq = AnswerFrequency(model.train_x[:, 1:])
        for index in development_people(model)[:3]:
            start = time.monotonic(); batch = CompletionBatch(model, model.train_x[index, 0]); elapsed = time.monotonic() - start
            direct = predict_with_reference(model, np.column_stack([np.full(375, batch.distance), SPACE.worlds]), evidence=True)
            for key in ('scores', 'neutral_scores', 'contrast', 'N', 'M', 'n_eff', 'supported', 'fallback'):
                np.testing.assert_array_equal(batch.points[key], direct[key], err_msg=rep + ':' + key)
            np.testing.assert_array_equal(batch.unique['Y'][batch.inverse], direct['Y'])
            t = time.monotonic()
            for strategy in STRATEGIES: replay_person(batch, freq, model.train_x[index, 1:], strategy)
            records.append({'rep': rep, 'person_id': int(model.train_ids[index]), 'unique_activation_vectors': batch.unique_count,
                            'completion_batch_seconds': elapsed, 'five_policy_seconds': time.monotonic() - t,
                            'direct_full_enumeration_equality': True})
    _json(out / 'profile.json', {'version': VERSION, 'records': records, 'all_equivalence_checks_passed': True})
    print(json.dumps(records, indent=2), flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--root', type=Path, default=Path('.'))
    parser.add_argument('--rep', choices=['B', 'C', 'E']); parser.add_argument('--fold', type=int, choices=range(5))
    parser.add_argument('--profile', action='store_true'); args = parser.parse_args(argv); root = args.root.resolve()
    def timeout(*_): raise TimeoutError('Registered per-command 900-second limit reached')
    signal.signal(signal.SIGALRM, timeout); signal.alarm(900)
    if args.profile:
        profile(root); signal.alarm(0); return
    out = root / 'results/rq2'; out.mkdir(parents=True, exist_ok=True)
    if (out / 'completion.json').exists(): raise RuntimeError('Recorded complete run cannot be overwritten')
    paths = ['connected/replay.py', 'connected/budget.py', 'tests/test_replay.py', 'PROTOCOL.md', 'data/raw/optima.dat', 'data/splits.csv',
             'empirical/inference.py', 'empirical/rule_learning.py', 'empirical/vocabulary.py', 'empirical/rq1_exploratory.py']
    identity = {'version': VERSION, 'source_kind': 'observed_view', 'initial_distance': 'exact_original_value',
                'source_sha256': {path: _sha(root / path) for path in paths}, 'sign_tolerance': SIGN_TOL,
                'adaptive_tie': 'expected_disclosure_bits_then_coarse_then_field', 'fixed_development_n': 64,
                'fixed_selection': 'mean_questions_then_disclosure_bits_then_exact_questions_then_order',
                'all_completion_count': 375, 'question_cost': 1,
                'model_sha256': {f'{rep}/outer_{fold}': _sha(root / f'results/rq1/models/{rep}/outer_{fold}.pkl') for rep in ('B', 'C', 'E') for fold in range(5)}}
    if (out / 'freeze.json').exists():
        if json.loads((out / 'freeze.json').read_text()) != identity: raise RuntimeError('Resume source/protocol/model identity changed')
    else: _json(out / 'freeze.json', identity)
    data = load_dataset(root / 'data/raw/optima.dat'); splits = pd.read_csv(root / 'data/splits.csv')
    if not np.array_equal(data.ids, splits.person_id): raise AssertionError('Data and split IDs differ')
    for rep in ([args.rep] if args.rep else ['B', 'C', 'E']):
        for fold in ([args.fold] if args.fold is not None else range(5)): run_chunk(root, rep, fold, data, splits, identity)
    if summarize(root): print('RQ2 COMPLETE: all 1522 people, 3 encodings, 5 policies.', flush=True)
    signal.alarm(0)


if __name__ == '__main__': main()
