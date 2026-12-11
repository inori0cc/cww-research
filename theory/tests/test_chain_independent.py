"""Independent connected-chain audit; never train, tune or rewrite producer files."""
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import gzip
import hashlib
import json
import pickle
import unittest

import numpy as np
import pandas as pd

from connected import replay as r, decode as d
from tests.test_independent_review import hats, independent_memberships

ROOT = Path(__file__).resolve().parents[1]
REPS = ('B', 'C', 'E')


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def lines(path):
    with gzip.open(path, 'rt', encoding='utf-8') as stream:
        for line in stream:
            yield json.loads(line)


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def save_part(part, value):
    path = ROOT / 'results/chain_independent_review.json'
    report = json.loads(path.read_text()) if path.exists() else {}
    report[part] = value
    report['reviewer_scope'] = 'Independent read-only code review, seven boundary tests and frozen-artifact checks; no retraining or method tuning'
    report['source_hashes'] = {p: sha(ROOT / p) for p in ('connected/replay.py', 'connected/decode.py', 'connected/budget.py', 'PROTOCOL.md', 'tests/test_chain_independent.py')}
    report['status'] = 'passed_with_interpretation_limit' if 'rq2' in report and 'rq3' in report else 'partial_audit_passed'
    report['limits'] = ['Optima observations are reused exploratory data, not independent confirmation',
                        'Bootstrap intervals condition on frozen models and development-selected plans; no fit-selection uncertainty is included',
                        'Closed-codebook recovery does not test human comprehension or purchase utility',
                        'Formal snapshots encode domain failures as insufficient: a zero out_of_domain_as_definite metric does not demonstrate recovery of the domain reason']
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n')


def visible_fixture(zero=False):
    yy = np.zeros((2, 201)) if zero else np.tile(hats(np.linspace(0, 1, 201), [0, .5, 1])[:, 1], (2, 1))
    return {'source_kind': 'observed_view', 'person_id': 3, 'rep': 'B', 'fold': 0,
            'model_hash': 'independent-fixture', 'strategy': 'adaptive_mixed', 'stage': 'initial',
            'Y': yy.tolist(), 'actualY': yy.tolist(), 'scores': [None, None] if zero else [.5, .5],
            'statuses': ['insufficient', 'insufficient'] if zero else ['ambiguous', 'at_reference'],
            'evidence': {'supported_all': [not zero, not zero]},
            'contrast_ranges': [[-.2, .2], [0., 0.]],
            'next_question': {'field': 'price_attitude', 'precision': 'coarse'}}


def independent_visible_metrics(snapshot, text, book):
    """Literal visible clauses and public shape table, without the producer parser."""
    clauses = [clause for clause in text.split('。') if '：' in clause]
    fields = dict(clause.split('：', 1) for clause in clauses)
    if len(fields) != len(clauses): raise AssertionError('Formal template has duplicate clauses')
    state_map = {v: k for k, v in book['states'].items()}
    names = ('半价卡', 'GA'); actual = np.asarray(snapshot['actualY']); states = []; support = []; width = []; degree = []
    truth_support = snapshot['evidence']['supported_all']; losses = []; zero_wrong = []
    scope = '历史模式，非购票建议。' in text
    for i, label in enumerate(names):
        states.append(state_map.get(fields.get(label + '状态')))
        support.append({'达标': True, '未达标': False}.get(fields.get(label + '支持')))
        width.append({'窄': 'narrow', '宽': 'wide', '未定': 'unknown'}.get(fields.get(label + '差范围')))
        phrase = fields.get(label + '程度'); present = phrase in book['expressions'] or phrase == '无集合'; degree.append(present)
        if phrase == '无集合': recovered = np.zeros(201)
        elif phrase in book['expressions']: recovered = np.asarray(book['expressions'][phrase]['Y'])
        else: recovered = None
        losses.append(1. if recovered is None else float(np.abs(actual[i] - recovered).mean()))
        zero_wrong.append(present and ((phrase == '无集合') != (actual[i].sum() == 0)))
    state_ok = [v is not None and v == truth for v, truth in zip(states, snapshot['statuses'])]
    support_ok = [v is not None and v == truth for v, truth in zip(support, truth_support)]
    width_truth = ['narrow' if high - low <= .1 else 'wide' for low, high in snapshot['contrast_ranges']]
    width_ok = [v is not None and v == truth for v, truth in zip(width, width_truth)]
    raw_q = fields.get('下一问'); q = snapshot['next_question']
    if q is None: field_ok = precision_ok = raw_q == '无'
    else:
        shown = raw_q.split('/') if raw_q is not None else []
        field_ok = bool(shown) and shown[0] == book['fields'][q['field']]
        precision_ok = len(shown) == 2 and shown[1] == book['precisions'][q['precision']]
    next_ok = field_ok and precision_ok; facts_ok = all(state_ok) and all(support_ok) and next_ok
    mean = lambda values: float(sum(values) / len(values))
    definite = {'above_reference', 'below_reference', 'at_reference'}
    return {'shape_l1': mean(losses), 'shape_l1_H': losses[0], 'shape_l1_G': losses[1],
            'degree_present': mean(degree), 'degree_fact_present': mean(degree), 'zero_set_misstatement': mean(zero_wrong),
            'scope_retained': float(scope), 'states_complete': float(all(state_ok)), 'state_accuracy': mean(state_ok),
            'state_misstatement': mean([v is not None and v != truth for v, truth in zip(states, snapshot['statuses'])]),
            'support_complete': float(all(support_ok)), 'support_accuracy': mean(support_ok),
            'support_overclaim': mean([not truth and v is True for v, truth in zip(support, truth_support)]),
            'width_complete': float(all(width_ok)), 'width_accuracy': mean(width_ok),
            'next_question_complete': float(next_ok), 'question_field_correct': float(field_ok), 'question_precision_correct': float(precision_ok),
            'ask_question_complete': float(next_ok) if q is not None else None,
            'ask_question_field_correct': float(field_ok) if q is not None else None,
            'ask_question_precision_correct': float(precision_ok) if q is not None else None,
            'state_support_next_complete': float(facts_ok),
            'all_facts_complete': float(scope and facts_ok and all(width_ok) and all(degree) and not any(zero_wrong)),
            'unsupported_as_definite': mean([not truth and v in definite for v, truth in zip(states, truth_support)]),
            'ambiguous_as_definite': mean([truth == 'ambiguous' and v in definite for v, truth in zip(states, snapshot['statuses'])]),
            'out_of_domain_as_definite': mean([truth == 'out_of_domain' and v in definite for v, truth in zip(states, snapshot['statuses'])]),
            'visible_characters': float(len(text))}


def independent_point_outputs(model, rep, distance):
    """Direct per-rule max/min, independent of the compressed-height engine."""
    worlds = np.asarray(list(product(range(1, 4), range(1, 6), range(1, 6), range(1, 6))))
    x = np.column_stack([np.full(len(worlds), distance), worlds])
    membership = independent_memberships(x, model, rep)
    basis = hats(model.output_grid, [0., .5, 1.]).T
    result = {key: np.zeros((375, 2)) for key in ('scores', 'neutral_scores', 'N', 'M', 'n_eff')}
    result.update(Y=np.zeros((375, 2, 201)), neutral_Y=np.zeros((375, 2, 201)))
    for p, rules in enumerate(model.rules):
        neutral_beta = hats([model.prior[p]], [0., .5, 1.])[0]
        individual = np.zeros((375, len(model.train_ids)))
        for j, rule in enumerate(rules):
            a = np.minimum.reduce([membership[f][:, t] for f, t in rule.antecedent])
            individual = np.maximum(individual, a[:, None] * model.rule_weights[p][:, j])
            beta = hats([rule.q_smooth], [0., .5, 1.])[0]
            for t in range(3):
                result['Y'][:, p] = np.maximum(result['Y'][:, p], np.minimum(np.minimum(a[:, None], beta[t]), basis[t]))
                result['neutral_Y'][:, p] = np.maximum(result['neutral_Y'][:, p], np.minimum(np.minimum(a[:, None], neutral_beta[t]), basis[t]))
        result['N'][:, p] = (individual > 0).sum(axis=1)
        result['M'][:, p] = individual.sum(axis=1)
        sq = np.square(individual).sum(axis=1)
        result['n_eff'][:, p] = np.divide(result['M'][:, p] ** 2, sq, out=np.zeros(375), where=sq > 0)
        fallback_y = np.minimum(neutral_beta[:, None], basis).max(axis=0)
        fallback = fallback_y @ model.output_grid / fallback_y.sum()
        for ykey, zkey in (('Y', 'scores'), ('neutral_Y', 'neutral_scores')):
            yy = result[ykey][:, p]
            result[zkey][:, p] = np.divide(yy @ model.output_grid, yy.sum(axis=1), out=np.full(375, fallback), where=yy.sum(axis=1) > 0)
    result['contrast'] = result['scores'] - result['neutral_scores']
    result['supported'] = ((result['N'] >= model.config['min_N']) & (result['M'] >= model.config['min_M']) &
                           (result['n_eff'] >= model.config['min_neff']))
    return worlds, result


class IndependentChainTests(unittest.TestCase):
    def test_all_reachable_answer_partitions_share_one_joint_probability(self):
        train = np.asarray([[1, 1, 1, 1]] * 7 + [[2, 2, 3, 4]] * 3 + [[3, 5, 2, 1]] * 2)
        frequency = r.AnswerFrequency(train)
        state_values = [(1, 2, 4, 6, 7)] + [(1, 2, 3, 4, 8, 16, 24, 31)] * 3
        n = 0
        for state in product(*state_values):
            worlds = r.SPACE.worlds
            valid = np.array([all(mask & (1 << (int(v) - 1)) for mask, v in zip(state, row)) for row in worlds])
            training = np.array([all(mask & (1 << (int(v) - 1)) for mask, v in zip(state, row)) for row in train])
            for question in r.SPACE.questions(state, True):
                channel = frequency.probabilities(state, question)
                masks = [child[question.field - 1] for child in channel['children']]
                self.assertEqual(sum(masks), state[question.field - 1])
                self.assertEqual(np.bitwise_or.reduce(masks), state[question.field - 1])
                base = train[training] if training.any() else worlds[valid]
                expected = [np.mean([(1 << (int(row[question.field - 1]) - 1)) & m != 0 for row in base]) for m in masks]
                np.testing.assert_allclose(channel['probabilities'], expected, atol=1e-15)
                self.assertEqual(channel['fallback'], not training.any())
                n += 1
        self.assertEqual(n, 5376)

    def test_three_state_and_support_stop_logic_exhaustively(self):
        for signs in product((-.01, 0., .01), repeat=3):
            for flags in product((False, True), repeat=3):
                contrast = np.column_stack([signs, np.zeros(3)])
                supported = np.column_stack([flags, np.ones(3, bool)])
                got = r.classify_completions(contrast, supported)
                if not all(flags): expected = 'insufficient'
                elif len(set(signs)) > 1: expected = 'ambiguous'
                else: expected = {-.01: 'below_reference', 0.: 'at_reference', .01: 'above_reference'}[signs[0]]
                self.assertEqual(got['statuses'], [expected, 'at_reference'])
                self.assertEqual(got['stop'], not any(flags) or expected in r.DEFINITE)
        out = r.classify_completions(np.ones((2, 2)), np.ones((2, 2), bool), True)
        self.assertTrue(out['stop'])
        self.assertEqual(out['statuses'], ['insufficient', 'insufficient'])

    def test_hidden_answers_are_read_only_after_query_and_zero_gain_continues(self):
        class XORBatch:
            def assess(self, state):
                worlds = r.SPACE.worlds[r.SPACE.compatible(state)]
                sign = np.logical_xor(worlds[:, 0] == 1, worlds[:, 1] == 1)
                ambiguous = len(set(sign)) > 1
                return {'stop': not ambiguous, 'uncertainty': int(ambiguous)}
        frequency = r.AnswerFrequency(r.SPACE.worlds)
        first_queries = set()
        original_selector = r.select_question
        for hidden in ([1, 1, 1, 1], [1, 5, 5, 5], [3, 1, 2, 2], [3, 5, 4, 4]):
            permissions = []; reads = []; queries = []
            class Guard:
                def __getitem__(self, index):
                    if not permissions or index != permissions.pop(0):
                        raise AssertionError('An answer was accessed before that query was fixed')
                    reads.append(index)
                    return hidden[index]
                def __iter__(self): raise AssertionError('Hidden answers must not be iterated')
            def guarded_selector(*args):
                q, record = original_selector(*args)
                if q is not None: permissions.append(q.field - 1); queries.append(q.field - 1)
                return q, record
            with patch.object(r, 'select_question', guarded_selector):
                trace = r.replay_person(XORBatch(), frequency, Guard(), 'adaptive_mixed')
            first_queries.add(trace[0]['question'])
            self.assertEqual(trace[0]['next_question']['expected_gain'], 0.)
            self.assertGreaterEqual(trace[-1]['questions'], 2)
            self.assertEqual(reads, queries)
            self.assertFalse(permissions)
        self.assertEqual(len(first_queries), 1)

    def test_aggregate_centroid_cannot_substitute_for_completion_certificate(self):
        grid = np.linspace(0, 1, 201); basis = hats(grid, [0, .5, 1]).T
        batch = r.CompletionBatch.__new__(r.CompletionBatch)
        batch.model = SimpleNamespace(prior=np.array([.5, .5]), output_grid=grid, rules=((), ()))
        batch.cache = {}; batch.out_of_domain = False
        batch.inverse = (r.SPACE.worlds[:, 0] > 1).astype(int)
        yy = np.stack([np.stack([basis[0], basis[1]]), np.stack([basis[2], basis[1]])])
        neutral = np.tile(basis[1], (2, 2, 1))
        z = (yy * grid).sum(axis=2) / yy.sum(axis=2)
        batch.unique = {'Y': yy, 'neutral_Y': neutral}
        batch.points = {'scores': z[batch.inverse], 'neutral_scores': np.full((375, 2), .5),
                        'contrast': (z - .5)[batch.inverse], 'supported': np.ones((375, 2), bool),
                        'N': np.full((375, 2), 100), 'M': np.full((375, 2), 100.),
                        'n_eff': np.full((375, 2), 100.), 'fallback': np.zeros((375, 2), bool)}
        assessed = batch.assess(r.SPACE.initial); output = batch.output(r.SPACE.initial)
        self.assertEqual(assessed['statuses'], ['ambiguous', 'at_reference'])
        self.assertAlmostEqual(output['contrast_scores'][0], 0., places=14)
        self.assertLess(assessed['contrast_ranges'][0][0], 0.)
        self.assertGreater(assessed['contrast_ranges'][0][1], 0.)

    def test_visible_codebook_only_and_zero_output_omissions(self):
        for phrase, expression in d.EXPRESSIONS.items():
            text = f'半价卡程度：{phrase}。'
            self.assertEqual(d.parse_visible(text)['degrees']['H']['weights'], expression['weights'])
        source = visible_fixture(True)
        text = d.render(source, 'fixed_facts_composite', 180)['text']
        self.assertEqual(d.score_visible(source, text)['shape_l1'], 0.)
        without_degree = '。'.join(clause for clause in text.split('。') if '程度' not in clause)
        scores = d.score_visible(source, without_degree)
        self.assertEqual(scores['shape_l1'], 1.)
        self.assertEqual(scores['degree_present'], 0.)
        self.assertEqual(scores['zero_set_misstatement'], 0.)
        partial = text.replace('价格态度/粗', '价格态度')
        self.assertEqual(d.score_visible(source, partial)['question_field_correct'], 1.)
        self.assertEqual(d.score_visible(source, partial)['question_precision_correct'], 0.)
        self.assertEqual(d.score_visible(source, partial)['ask_question_complete'], 0.)
        p = d.parse_visible(partial)
        self.assertIsNone(p['next_question']['precision'])
        # Contradictory visible clauses are unresolved even when one agrees with truth.
        conflict = text + '半价卡状态：高于中性基准。'
        self.assertIsNone(d.parse_visible(conflict)['states']['H'])
        self.assertEqual(d.score_visible(source, conflict)['states_complete'], 0.)

    def test_stage_person_and_actual_ask_denominators(self):
        rows = []
        for pid, initial, terminal_n in ((1, 0., 5), (2, 1., 1)):
            rows.append(dict(person_id=pid, rep='C', method='fixed_facts_single', budget=60,
                             stage='initial', strategy='shared', actual_ask=pid == 1,
                             shape_l1=initial, ask_question_complete=0. if pid == 1 else None))
            for j in range(terminal_n):
                rows.append(dict(person_id=pid, rep='C', method='fixed_facts_single', budget=60,
                                 stage='terminal', strategy=str(j), actual_ask=False,
                                 shape_l1=1-initial, ask_question_complete=None))
        got = d.aggregate_person_rows(rows, ('shape_l1', 'ask_question_complete'))
        self.assertEqual([v['shape_l1'] for v in got], [.5, .5])
        self.assertEqual([v['ask_question_complete'] for v in got], [0., None])
        self.assertEqual([v['ask_state_count'] for v in got], [1, 0])
        self.assertEqual([v['terminal_observations'] for v in got], [5, 1])

    def test_frozen_model_completions_against_direct_rule_arithmetic(self):
        if not all((ROOT / f"results/rq1/models/{rep}/outer_0.pkl").exists() for rep in REPS):
            self.skipTest("Run RQ1 before checking its fitted models")
        for rep in REPS:
            model = pickle.loads((ROOT / f'results/rq1/models/{rep}/outer_0.pkl').read_bytes())
            distance = float(np.median(model.train_x[:, 0]))
            _, expected = independent_point_outputs(model, rep, distance)
            got = r.CompletionBatch(model, distance)
            for key in ('scores', 'neutral_scores', 'contrast', 'N', 'M', 'n_eff', 'supported'):
                np.testing.assert_allclose(got.points[key], expected[key], atol=2e-12, rtol=1e-12, err_msg=rep + ':' + key)
            np.testing.assert_array_equal(got.unique['Y'][got.inverse], expected['Y'])
            np.testing.assert_array_equal(got.unique['neutral_Y'][got.inverse], expected['neutral_Y'])


class IndependentChainArtifacts(unittest.TestCase):
    def test_rq2_completed_artifacts(self):
        from empirical.data import load_dataset
        out = ROOT / 'results/rq2'
        if not (out / 'completion.json').exists(): self.skipTest('Formal RQ2 results have not completed')
        data = load_dataset(ROOT / 'data/raw/optima.dat'); lookup = {int(pid): i for i, pid in enumerate(data.ids)}
        splits = pd.read_csv(ROOT / 'data/splits.csv'); fold_by_id = dict(zip(splits.person_id, splits.outer_fold))
        freeze = json.loads((out / 'freeze.json').read_text()); completion = json.loads((out / 'completion.json').read_text())
        for path, digest in freeze['source_sha256'].items(): self.assertEqual(sha(ROOT / path), digest)
        models = {}; selected = {}; samples = {}; dev_people = set(); plan_count = 0
        for rep in REPS:
            for fold in range(5):
                key = (rep, fold); path = ROOT / f'results/rq1/models/{rep}/outer_{fold}.pkl'
                model = pickle.loads(path.read_bytes()); models[key] = model
                self.assertEqual(sha(path), freeze['model_sha256'][f'{rep}/outer_{fold}'])
                chunk = out / rep / f'outer_{fold}'; cf = json.loads((chunk / 'freeze.json').read_text())
                self.assertEqual(cf['global_identity'], freeze); self.assertEqual(cf['model_hash'], model.model_hash)
                ids = sorted(map(int, model.train_ids), key=lambda pid: hashlib.sha256(f'connected-fixed-development-v1|{pid}'.encode()).hexdigest())[:64]
                dev = json.loads((chunk / 'development_sampling.json').read_text())
                self.assertEqual(dev['ids'], ids); self.assertFalse(set(ids) & set(model.validation_ids)); dev_people.update(ids)
                plans = pd.read_csv(chunk / 'strategy_selection.csv', float_precision='round_trip')
                self.assertEqual(len(plans), 48); self.assertEqual(plans.development_n.unique().tolist(), [64]); plan_count += len(plans)
                for strategy, eligibility in (('fixed_exact', plans['mode'].eq('exact')), ('fixed_mixed', np.ones(48, bool))):
                    candidates = plans.loc[eligibility].copy()
                    for metric in ('mean_questions', 'mean_disclosure_bits'):
                        candidates = candidates[candidates[metric] <= candidates[metric].min() + 1e-12]
                    winner = min(candidates.itertuples(), key=lambda v: (v.mean_exact_questions, tuple(json.loads(v.order)), v.mode))
                    flagged = plans.loc[plans['selected_' + strategy]]
                    self.assertEqual(flagged.plan_index.tolist(), [winner.plan_index])
                    order = json.loads(winner.order)
                    selected[(rep, fold, strategy)] = ([(j, 'coarse') for j in order] if winner.mode == 'coarse_then_exact' else []) + [(j, 'exact') for j in order]
                sampled_id = int(min(model.validation_ids)); index = lookup[sampled_id]
                worlds, expected = independent_point_outputs(model, rep, data.x[index, 0])
                samples[(rep, sampled_id)] = (worlds, expected)
        counts = Counter(); primary_expected = set(); first_asks_expected = set(); prior = None; previous_key = None
        fixed_position = 0; first_seen = False; endpoint = {}; probability_cache = {}; direct_states = 0
        source_domain_ids = set(); statuses_domain = 0; empty_targets = 0
        for snap in lines(out / 'snapshots.jsonl.gz'):
            rep, fold, pid, strategy = snap['rep'], int(snap['fold']), int(snap['person_id']), snap['strategy']
            model = models[(rep, fold)]; person = data.x[lookup[pid]]; key = (rep, pid, strategy)
            self.assertEqual(snap['model_hash'], model.model_hash); self.assertEqual(fold_by_id[pid], fold)
            self.assertIn(pid, model.validation_ids); self.assertNotIn(pid, model.train_ids)
            self.assertEqual(snap['known_state'][r.FEATURES[0]]['exact'], person[0])
            allowed = [snap['known_state'][r.FEATURES[j]]['allowed'] for j in range(1, 5)]
            self.assertTrue(all(int(v) in a for v, a in zip(person[1:], allowed)))
            self.assertEqual(snap['completion_count'], int(np.prod([len(a) for a in allowed])))
            levels = [0 if len(a) == n else 2 if len(a) == 1 else 1 for a, n in zip(allowed, (3, 5, 5, 5))]
            self.assertEqual(snap['disclosure_levels'], levels)
            self.assertAlmostEqual(snap['disclosure_bits'], sum(np.log2(n / len(a)) for a, n in zip(allowed, (3, 5, 5, 5))), places=12)
            domain = bool(np.log1p(person[0]) < model.vocabulary.centers[0][0] or np.log1p(person[0]) > model.vocabulary.centers[0][-1])
            self.assertEqual(snap['out_of_domain'], domain)
            if domain: source_domain_ids.add(pid)
            statuses_domain += sum(s == 'out_of_domain' for s in snap['statuses'])
            empty_targets += sum(snap['empty_output'])
            if key != previous_key:
                self.assertEqual(snap['step'], 0); self.assertEqual(allowed, [list(range(1, n + 1)) for n in (3, 5, 5, 5)])
                fixed_position = 0; first_seen = False
            else:
                self.assertIsNotNone(prior['next_question'])
                q = prior['next_question']; field = q['field_index']; before = [prior['known_state'][r.FEATURES[j]]['allowed'] for j in range(1, 5)]
                expected = [list(a) for a in before]; answer = int(person[field])
                groups = ([[1], [2, 3]] if field == 1 else [[1, 2], [3], [4, 5]]) if q['precision'] == 'coarse' else [[answer]]
                expected[field - 1] = next(a for a in groups if answer in a)
                self.assertEqual(allowed, expected); self.assertEqual(snap['step'], prior['step'] + 1)
                self.assertEqual(snap['exact_questions'], prior['exact_questions'] + int(q['precision'] == 'exact'))
            support = snap['evidence']['supported_all']
            expected_status = []
            for p, ((lo, hi), ok) in enumerate(zip(snap['contrast_ranges'], support)):
                supported_minima = snap['evidence']['N'][p] >= 30 and snap['evidence']['M'][p] >= 15 and snap['evidence']['n_eff'][p] >= 30
                self.assertEqual(ok, supported_minima and not domain)
                expected_status.append('insufficient' if not ok else 'above_reference' if lo > 1e-12 else 'below_reference' if hi < -1e-12 else 'at_reference' if lo >= -1e-12 and hi <= 1e-12 else 'ambiguous')
            self.assertEqual(snap['statuses'], expected_status)
            q = snap['next_question']; self.assertEqual(snap['action'], 'ask' if q is not None else 'stop')
            counts[(rep, fold, 'trajectory')] += 1
            if q is not None:
                counts[(rep, fold, 'ask')] += 1
                if not first_seen: first_asks_expected.add(canonical_hash(snap)); first_seen = True
                field = q['field_index']; precision = q['precision']
                self.assertGreater(len(allowed[field - 1]), 1)
                if precision == 'coarse': self.assertEqual(len(allowed[field - 1]), (3, 5, 5, 5)[field - 1])
                if not strategy.startswith('adaptive'):
                    plan = [(j, 'exact') for j in range(1, 5)] if strategy == 'full_exact' else selected[(rep, fold, strategy)]
                    while True:
                        f, prec = plan[fixed_position]; fixed_position += 1
                        if len(allowed[f - 1]) > 1 and (prec == 'exact' or len(allowed[f - 1]) == (3, 5, 5, 5)[f - 1]): break
                    self.assertEqual((field, precision), (f, prec))
                probability_key = (rep, fold, tuple(tuple(a) for a in allowed))
                if probability_key not in probability_cache:
                    compatible = np.all(np.column_stack([np.isin(model.train_x[:, j], allowed[j - 1]) for j in range(1, 5)]), axis=1)
                    probability_cache[probability_key] = model.train_x[compatible, 1:]
                conditional = probability_cache[probability_key]; self.assertEqual(len(conditional), q['training_condition_count'])
                self.assertEqual(len(conditional) == 0, q['uniform_fallback'])
                base = conditional if len(conditional) else np.asarray(list(product(*allowed)))
                for answer in q['answer_probabilities']:
                    self.assertAlmostEqual(answer['probability'], float(np.isin(base[:, field - 1], answer['allowed']).mean()), places=14)
            else:
                self.assertEqual(snap['stage'], 'terminal')
                self.assertTrue(domain or all(s in r.DEFINITE or u == 1 for s, u in zip(snap['statuses'], snap['unsupported_fraction'])))
                endpoint[key] = snap
                primary_expected.add(canonical_hash(snap))
            if strategy == 'adaptive_mixed' and snap['step'] == 0:
                primary_expected.add(canonical_hash({**snap, 'stage': 'initial', 'snapshot_role': 'initial'}))
            if (rep, pid) in samples:
                worlds, direct = samples[(rep, pid)]
                idx = np.all(np.column_stack([np.isin(worlds[:, j], allowed[j]) for j in range(4)]), axis=1)
                np.testing.assert_allclose(snap['Y'], direct['Y'][idx].max(axis=0), atol=1e-14)
                np.testing.assert_allclose(snap['contrast_ranges'], np.column_stack([direct['contrast'][idx].min(axis=0), direct['contrast'][idx].max(axis=0)]), atol=2e-12)
                for metric in ('N', 'M', 'n_eff'):
                    np.testing.assert_allclose(snap['evidence'][metric], direct[metric][idx].min(axis=0), atol=2e-10, rtol=1e-12)
                direct_states += 1
            prior = snap; previous_key = key
        self.assertEqual(set(map(canonical_hash, lines(out / 'primary_snapshots.jsonl.gz'))), primary_expected)
        self.assertEqual(set(map(canonical_hash, lines(out / 'first_ask_snapshots.jsonl.gz'))), first_asks_expected)
        self.assertEqual(len(primary_expected), 1522 * 3 * 6)
        people = pd.read_csv(out / 'person_results.csv', float_precision='round_trip')
        self.assertEqual(len(people), 1522 * 3 * 5)
        self.assertTrue(people.groupby(['rep', 'strategy']).person_id.nunique().eq(1522).all())
        self.assertTrue(people.groupby(['rep', 'strategy', 'person_id']).size().eq(1).all())
        for row in people.itertuples():
            snap = endpoint[(row.rep, row.person_id, row.strategy)]; full = endpoint[(row.rep, row.person_id, 'full_exact')]
            self.assertEqual(snap['statuses'], full['statuses'])
            self.assertEqual(row.questions, snap['questions']); self.assertEqual(row.exact_questions, snap['exact_questions'])
            self.assertAlmostEqual(row.disclosure_bits, snap['disclosure_bits'], places=12)
            self.assertEqual(row.model_hash, snap['model_hash'])
            self.assertEqual([row.status_half, row.status_ga], snap['statuses'])
            self.assertEqual(row.all_targets_decided, all(s in r.DEFINITE for s in snap['statuses']))
        for chunk in completion['chunks']:
            key = (chunk['rep'], chunk['fold'])
            self.assertEqual(chunk['trajectory_snapshots'], counts[(*key, 'trajectory')])
            self.assertEqual(chunk['ask_state_count'], counts[(*key, 'ask')])
        summary = pd.read_csv(out / 'summary.csv', float_precision='round_trip')
        for row in summary.itertuples():
            g = people[(people.rep == row.rep) & (people.strategy == row.strategy)]
            for metric in ('questions', 'exact_questions', 'coarse_questions', 'disclosure_bits', 'disclosure_level_sum'):
                self.assertAlmostEqual(getattr(row, 'mean_' + metric), float(g[metric].mean()), places=12)
            self.assertEqual(row.out_of_domain_n, int(g.out_of_domain.sum()))
        paired = pd.read_csv(out / 'paired_bootstrap.csv', float_precision='round_trip')
        for rep in REPS:
            rng = np.random.default_rng(20261211 + ord(rep)); draws = rng.multinomial(1522, np.full(1522, 1 / 1522), size=2000)
            for row in paired[paired.rep == rep].itertuples():
                a, b = row.comparison.split('-minus-')
                aa = people[(people.rep == rep) & (people.strategy == a)].sort_values('person_id')
                bb = people[(people.rep == rep) & (people.strategy == b)].sort_values('person_id')
                np.testing.assert_array_equal(aa.person_id, bb.person_id)
                delta = aa[row.metric].to_numpy(float) - bb[row.metric].to_numpy(float)
                estimates = (draws * delta[None, :]).sum(axis=1) / 1522
                self.assertAlmostEqual(row.difference, float(delta.mean()), places=12)
                np.testing.assert_allclose([row.low, row.high], np.quantile(estimates, [.025, .975]), atol=2e-12)
        save_part('rq2', {'status': 'passed', 'models_and_training_splits': len(models), 'fixed_plan_rows_checked': plan_count,
            'trajectory_snapshots_checked': sum(v for k, v in counts.items() if k[-1] == 'trajectory'),
            'primary_snapshot_identities_checked': len(primary_expected), 'first_ask_identities_checked': len(first_asks_expected),
            'person_policy_rows_checked': len(people), 'independent_people': 1522,
            'sampled_complete_worlds_recomputed': len(samples) * 375, 'sampled_trajectory_states_recomputed': direct_states,
            'paired_intervals_recomputed': len(paired), 'bootstrap_replicates': 2000,
            'actual_out_of_domain_unique_people': sorted(source_domain_ids), 'out_of_domain_status_targets': statuses_domain,
            'zero_output_target_observations': empty_targets,
            'limitations': ['Saved fixed-plan objective values checked for selection arithmetic and train-only membership; 48-by-64 development replays were not independently rerun for every model',
                           'Direct per-rule 375-world inference independently recomputed for one deterministically selected outer person per model, not every person'],
            'artifact_hashes': {p: sha(out / p) for p in ('freeze.json', 'completion.json', 'person_results.csv', 'summary.csv', 'paired_bootstrap.csv', 'primary_snapshots.jsonl.gz')}})

    def test_rq3_completed_artifacts(self):
        out = ROOT / 'results/rq3'
        if not (out / 'execution.json').exists(): self.skipTest('Formal RQ3 results have not completed')
        execution = json.loads((out / 'execution.json').read_text()); book = json.loads((out / 'public_codebook.json').read_text())
        self.assertEqual(execution['code_sha256'], sha(ROOT / 'connected/decode.py'))
        self.assertEqual(execution['input_sha256'], sha(ROOT / 'results/rq2/primary_snapshots.jsonl.gz'))
        for path, digest in execution['output_sha256'].items(): self.assertEqual(sha(out / path), digest)
        sums = {}; denominators = {}; source_counts = Counter(); source_asks = Counter(); domain_counts = Counter(); zero_counts = Counter()
        metrics = tuple(d.METRICS); nmetric = len(metrics); text_count = 0; max_error = 0.; ids_by_rep = defaultdict(set); hashes = set()
        rendered = iter(lines(out / 'visible_outputs.jsonl.gz')); domains = set(); empty_degree_recovered = 0
        for index, snapshot in enumerate(lines(ROOT / 'results/rq2/primary_snapshots.jsonl.gz'), 1):
            rep = snapshot['rep']; pid = int(snapshot['person_id']); stage = snapshot['stage']; sid = canonical_hash(snapshot)
            identity = (rep, pid, snapshot['strategy'], stage); self.assertNotIn(identity, hashes); hashes.add(identity)
            self.assertIn(stage, ('initial', 'terminal')); ids_by_rep[rep].add(pid); source_counts[(rep, stage)] += 1
            source_asks[rep] += snapshot['next_question'] is not None
            if snapshot['out_of_domain']: domain_counts[rep] += 1; domains.add(pid)
            zero_counts[rep] += sum(snapshot['empty_output'])
            pairs = set()
            for _ in range(12):
                row = next(rendered); text_count += 1
                self.assertEqual(row['source_line'], index); self.assertEqual(row['snapshot_sha256'], sid)
                self.assertEqual((row['rep'], row['person_id'], row['strategy'], row['stage']), identity)
                self.assertEqual(row['actual_ask'], snapshot['next_question'] is not None)
                self.assertEqual(row['length'], len(row['text'])); self.assertLessEqual(len(row['text']), row['budget'])
                self.assertEqual(len(row['fact_menu']), 10)
                pairs.add((row['method'], row['budget']))
                expected = independent_visible_metrics(snapshot, row['text'], book)
                a = np.asarray([np.nan if expected[m] is None else expected[m] for m in metrics])
                b = np.asarray([np.nan if row['metrics'][m] is None else row['metrics'][m] for m in metrics])
                if not np.array_equal(np.isnan(a), np.isnan(b)): raise AssertionError('Conditional metric denominator mismatch')
                err = float(np.nanmax(np.abs(a - b))); max_error = max(max_error, err)
                if err > 2e-12: raise AssertionError(f'Visible metric differs for source {index}: {err}')
                self.assertEqual(row['parsed_visible'], d.parse_visible(row['text']))
                key = (pid, rep, row['method'], int(row['budget']))
                if key not in sums:
                    sums[key] = np.zeros((2, nmetric)); denominators[key] = np.zeros((2, nmetric), int)
                stage_index = 0 if stage == 'initial' else 1
                sums[key][stage_index] += np.nan_to_num(a); denominators[key][stage_index] += np.isfinite(a)
                empty_degree_recovered += sum(bool(snapshot['empty_output'][j]) and f'{label}程度：无集合。' in row['text'] for j, label in enumerate(('半价卡', 'GA')))
            self.assertEqual(pairs, set(product(d.METHODS, d.BUDGETS)))
        self.assertIsNone(next(rendered, None)); self.assertEqual(text_count, execution['rendered_texts'])
        self.assertEqual(len(hashes), execution['primary_snapshots']); self.assertEqual(dict(source_asks), execution['ask_state_count'])
        self.assertEqual({rep: len(ids) for rep, ids in ids_by_rep.items()}, {'B': 1522, 'C': 1522, 'E': 1522})
        people = pd.read_csv(out / 'person_metrics.csv', float_precision='round_trip'); self.assertEqual(len(people), len(sums))
        for row in people.itertuples():
            key = (row.person_id, row.rep, row.method, row.budget); counts = denominators[key]
            stage_means = np.divide(sums[key], counts, out=np.full((2, nmetric), np.nan), where=counts > 0)
            n = np.isfinite(stage_means).sum(axis=0)
            expected = np.divide(np.nansum(stage_means, axis=0), n, out=np.full(nmetric, np.nan), where=n > 0)
            np.testing.assert_allclose([getattr(row, m) for m in metrics], expected, atol=2e-12, equal_nan=True)
            self.assertEqual((row.initial_observations, row.terminal_observations, row.strategy_count), (1, 5, 5))
            self.assertEqual(row.ask_state_count, int(np.isfinite(getattr(row, 'ask_question_complete'))))
        summary = pd.read_csv(out / 'summary.csv', float_precision='round_trip')
        for row in summary.itertuples():
            group = people[(people.rep == row.rep) & (people.method == row.method) & (people.budget == row.budget)]
            self.assertEqual(len(group), 1522); self.assertEqual(row.people, 1522)
            self.assertEqual(row.source_state_count, source_counts[(row.rep, 'initial')] + source_counts[(row.rep, 'terminal')])
            self.assertEqual(row.ask_state_count, source_asks[row.rep]); self.assertEqual(row.ask_people, int(group.ask_state_count.gt(0).sum()))
            np.testing.assert_allclose([getattr(row, m) for m in metrics], group[list(metrics)].mean().to_numpy(), atol=2e-12, equal_nan=True)
        paired = pd.read_csv(out / 'paired.csv', float_precision='round_trip'); rng = np.random.default_rng(20261211); ci_checked = 0
        sampled_metrics = {'shape_l1', 'all_facts_complete', 'ask_question_complete'}
        for rep in REPS:
            for budget in d.BUDGETS:
                counts = rng.multinomial(1522, np.full(1522, 1 / 1522), size=2000)
                for row in paired[(paired.rep == rep) & (paired.budget == budget)].itertuples():
                    aa = people[(people.rep == rep) & (people.budget == budget) & (people.method == row.method_a)].sort_values('person_id')
                    bb = people[(people.rep == rep) & (people.budget == budget) & (people.method == row.method_b)].sort_values('person_id')
                    np.testing.assert_array_equal(aa.person_id, bb.person_id)
                    delta = aa[row.metric].to_numpy() - bb[row.metric].to_numpy(); good = np.isfinite(delta)
                    self.assertEqual(row.paired_people, int(good.sum()))
                    self.assertAlmostEqual(row.mean_a_minus_b, float(delta[good].mean()), places=12)
                    if row.metric in sampled_metrics:
                        denominator = counts[:, good].sum(axis=1)
                        samples = (counts[:, good] * delta[good]).sum(axis=1) / denominator
                        np.testing.assert_allclose([row.ci_lower, row.ci_upper], np.quantile(samples, [.025, .975]), atol=2e-12)
                        ci_checked += 1
        save_part('rq3', {'status': 'passed_with_domain_reason_limit', 'source_snapshot_identities': len(hashes), 'visible_outputs_independently_scored': text_count,
            'person_metric_rows_reaggregated': len(people), 'independent_people_per_rep': {rep: len(ids) for rep, ids in ids_by_rep.items()},
            'summary_rows_recomputed': len(summary), 'paired_points_and_denominators_checked': len(paired),
            'paired_intervals_independently_recomputed': ci_checked, 'interval_metrics': sorted(sampled_metrics), 'bootstrap_replicates': 2000,
            'max_visible_metric_absolute_difference': max_error, 'actual_ask_counts_per_rep': dict(source_asks),
            'out_of_domain_unique_person_ids': sorted(domains), 'out_of_domain_primary_states_per_rep': dict(domain_counts),
            'out_of_domain_status_denominator': 0, 'zero_output_targets_per_rep': dict(zero_counts), 'explicit_zero_target_phrases': empty_degree_recovered,
            'domain_issue': {'severity': 'nonblocking_interpretation_limit', 'source': 'connected/replay.py:classify_completions; connected/decode.py:_score',
                             'fact': 'Actual domain-excluded states use insufficient, so the out_of_domain_as_definite predicate never has an applicable domain status',
                             'required_reporting': 'Do not claim domain-reason recovery from this metric; actual domain flags, unsupported state safety and the zero applicable status count are different quantities'},
            'limitations': ['72 of 744 paired intervals independently recomputed (three preregistered audit dimensions across all budgets/reps/comparisons); all paired points and denominators checked',
                           'Formal unique template clauses independently parsed; adversarial conflicts, missing query precision and no-set/omission semantics tested separately'],
            'artifact_hashes': {p: sha(out / p) for p in ('execution.json', 'protocol.json', 'visible_outputs.jsonl.gz', 'person_metrics.csv', 'summary.csv', 'paired.csv')}})


if __name__ == '__main__':
    unittest.main()
