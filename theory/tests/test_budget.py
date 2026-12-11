"""Hand-checked invariants for summary-budget selection, not outcome tests."""
import importlib
import tempfile
import unittest
from pathlib import Path

import numpy as np


class BudgetTests(unittest.TestCase):
    def setUp(self):
        try:
            self.b = importlib.import_module('connected.budget')
        except ModuleNotFoundError:
            self.fail('The summary-budget implementation is not present yet.')

    def test_union_counts_each_person_once_and_balances_classes(self):
        w = np.array([[1., 1.], [.5, 0.], [0., .5], [0., 0.]])
        result = self.b.coverage_metrics(w, np.array([1, 0, 0, 0]))
        self.assertAlmostEqual(result['balanced_coverage'], 2 / 3)
        self.assertAlmostEqual(result['positive_coverage'], 1.)
        self.assertAlmostEqual(result['negative_coverage'], 1 / 3)
        self.assertAlmostEqual(result['union_M'], 2.)
        self.assertEqual(result['union_N'], 3)
        self.assertAlmostEqual(result['redundancy_fraction'], 1 / 3)

    def test_majority_only_coverage_gets_half_not_ninety_percent(self):
        y = np.r_[1, np.zeros(9, dtype=int)]
        result = self.b.coverage_metrics((1 - y)[:, None], y)
        self.assertEqual(result['balanced_coverage'], .5)
        empty = self.b.coverage_metrics(np.empty((10, 0)), y)
        self.assertEqual(empty['balanced_coverage'], 0.)
        self.assertEqual(empty['redundancy_fraction'], 0.)

    def test_low_rate_supported_rule_needs_no_positive_count_gate(self):
        y = np.r_[np.ones(30, dtype=int), np.zeros(30, dtype=int)]
        w = (1 - y).astype(float)
        stat = self.b.rule_statistics(w, y)
        self.assertEqual(stat['positive_count'], 0)
        self.assertEqual(stat['negative_count'], 30)
        self.assertEqual(stat['q'], 0.)
        self.assertTrue(self.b.valid_summary(-.5, stat))

    def test_direction_requires_nonzero_reproduction_and_support(self):
        stat = {'N': 30, 'M': 15., 'n_eff': 30., 'delta': .1}
        self.assertTrue(self.b.valid_summary(.2, stat))
        self.assertFalse(self.b.valid_summary(-.2, stat))
        self.assertFalse(self.b.valid_summary(1e-16, stat))
        self.assertFalse(self.b.valid_summary(.2, {**stat, 'delta': 0.}))
        self.assertFalse(self.b.valid_summary(.2, {**stat, 'n_eff': 29.9}))

    def test_smallest_budget_retaining_target_not_largest_score(self):
        curves = np.array([[0., .6, .9, .92, .94]] * 3)
        self.assertEqual(self.b.choose_budget(curves, curves, .95), 2)
        self.assertEqual(self.b.choose_budget(curves, curves, .90), 2)
        self.assertEqual(self.b.choose_budget(curves, curves, 1.), 4)
        self.assertEqual(self.b.choose_budget(np.zeros((3, 25)), np.zeros((3, 25)), .95), 0)
        with self.assertRaises(ValueError):
            self.b.choose_budget(np.array([[0., np.nan]]), np.zeros((1, 2)), .95)

    def test_weak_broad_rule_cannot_saturate_association_prematurely(self):
        coverage = np.array([[0., .99, 1., 1.]] * 3)
        association = np.array([[0., .01, .08, .1]] * 3)
        self.assertEqual(self.b.choose_budget(coverage, association, .95), 3)
        self.assertEqual(self.b.choose_budget(coverage, np.zeros_like(coverage), .95), 1)

    def test_association_strength_uses_weaker_reproduced_effect(self):
        stat = {'N': 30, 'M': 15., 'n_eff': 30., 'delta': -.1}
        self.assertEqual(self.b.summary_strength(-.3, stat), .1)
        self.assertEqual(self.b.summary_strength(.3, stat), 0.)

    def test_curves_use_only_valid_rules_without_reordering(self):
        w = np.array([[1., 0., 0.], [0., 1., 0.], [0., 0., 1.], [0., 0., 0.]])
        y = np.array([1, 1, 0, 0])
        curve = self.b.prefix_curve(w, y, np.array([False, True, True]), max_k=4)
        np.testing.assert_allclose([r['effective_balanced_coverage'] for r in curve], [0., 0., .25, .5, .5])
        self.assertEqual(curve[4]['actual_rules'], 3)
        self.assertEqual(curve[4]['effective_rules'], 2)

    def test_prefix_model_keeps_task_order_and_empty_fallback(self):
        from empirical.representations import fit_exploratory
        from empirical.inference import mapped_prior_scores, predict_exact
        rng = np.random.default_rng(54)
        x = np.column_stack([rng.uniform(1, 90, 180), rng.integers(1, 4, 180), rng.integers(1, 6, (180, 3))])
        y = np.column_stack([x[:, 2] < 3, x[:, 1] == 3]).astype(int)
        full, _ = fit_exploratory(x, y, np.arange(180), 'C', 3, 10000)
        model = self.b.prefix_model(full, (0, 2))
        self.assertEqual(tuple(map(len, model.rules)), (0, 2))
        np.testing.assert_array_equal(model.rule_weights[1], full.rule_weights[1][:, :2])
        np.testing.assert_array_equal(model.thresholds, [0., 0.])
        out = predict_exact(model, x[:5])
        self.assertTrue(out['fallback'][:, 0].all())
        np.testing.assert_array_equal(out['scores'][:, 0], np.full(5, mapped_prior_scores(model)[0]))
        self.assertNotEqual(full.model_hash, model.model_hash)
        self.assertEqual(model.model_hash, self.b.prefix_model(full, (0, 2)).model_hash)
        self.assertEqual(model.train_ids_hash, full.train_ids_hash)

    def test_neutral_rule_contrast_is_zero_at_every_activation_strength(self):
        from dataclasses import replace
        from empirical.representations import fit_exploratory
        from empirical.inference import output_memberships
        rng = np.random.default_rng(72)
        x = np.column_stack([rng.uniform(1, 90, 180), rng.integers(1, 4, 180), rng.integers(1, 6, (180, 3))])
        y = np.column_stack([x[:, 2] < 3, x[:, 1] == 3]).astype(int)
        full, _ = fit_exploratory(x, y, np.arange(180), 'E', 3, 10000)
        model = self.b.prefix_model(full, (2, 3))
        neutral_rules = tuple(tuple(replace(r, beta=output_memberships([model.prior[p]])[0]) for r in rr)
                              for p, rr in enumerate(model.rules))
        neutral_model = replace(model, rules=neutral_rules)
        result = self.b.predict_with_reference(neutral_model, x)
        np.testing.assert_array_equal(result['contrast'], np.zeros((180, 2)))
        empty = self.b.predict_with_reference(self.b.prefix_model(full, (0, 0)), x[:2])
        np.testing.assert_array_equal(empty['contrast'], np.zeros((2, 2)))
        self.assertFalse(empty['supported'].any())

    def test_bootstrap_recomputes_support_instead_of_freezing_test_mask(self):
        y = np.r_[np.ones(40, dtype=int), np.zeros(40, dtype=int)]
        w = np.zeros((80, 1))
        w[40:70, 0] = 1.
        counts = np.ones((2, 80), dtype=int)
        counts[1, 55:70] = 0
        counts[1, 70:75] = 3
        counts[1, 75:80] = 2
        metrics = self.b.bootstrap_batch(w, y, np.array([-.5]), counts)
        np.testing.assert_allclose(metrics['Cb'], [.375, 0.])
        np.testing.assert_allclose(metrics['Ab'], [.1875, 0.])
        np.testing.assert_allclose(metrics['raw_Cb'], [.375, .1875])

    def test_freeze_refuses_to_overwrite_existing_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'rq1'
            self.b.reserve_run(out, {'source': 'a'})
            with self.assertRaises(FileExistsError):
                self.b.reserve_run(out, {'source': 'a'})
            with self.assertRaises(FileExistsError):
                self.b.reserve_run(out, {'source': 'b'})


if __name__ == '__main__':
    unittest.main()
