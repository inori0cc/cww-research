from dataclasses import replace
import unittest
import numpy as np


def toy_model():
    from empirical.rule_learning import fit_rules
    rng=np.random.default_rng(4242)
    x=np.column_stack([np.linspace(.1,100,90),rng.integers(1,4,90),rng.integers(1,6,(90,3))])
    y=np.column_stack([(x[:,1]==1).astype(int),(x[:,2]>=4).astype(int)])
    return fit_rules(x,y,np.arange(90),{'K':8,'min_N':1,'min_M':.01,'min_neff':1},validation_ids=np.arange(100,105))


class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.model=toy_model()

    def test_exact_completion_count_and_truthful_refinement(self):
        from connected.replay import SPACE,Question
        self.assertEqual(len(SPACE.worlds),375)
        s=SPACE.initial
        s=SPACE.reveal(s,Question(1,'coarse'),3)
        self.assertEqual(SPACE.values(s,1),[2,3])
        s=SPACE.reveal(s,Question(2,'coarse'),3)
        self.assertEqual(SPACE.values(s,2),[3])
        self.assertEqual(SPACE.levels(s)[1],2)
        self.assertNotIn(Question(2,'exact'),SPACE.questions(s,True))
        with self.assertRaises(ValueError):SPACE.reveal(s,Question(1,'exact'),1)

    def test_same_activation_neutrality_and_fixed_prior_counterexample(self):
        from empirical.inference import output_memberships,mapped_prior_scores
        from connected.budget import predict_with_reference
        m=self.model
        rules=tuple(tuple(replace(r,q=float(m.prior[p]),q_smooth=float(m.prior[p]),beta=output_memberships([m.prior[p]])[0]) for r in rr) for p,rr in enumerate(m.rules))
        neutral=replace(m,rules=rules)
        result=predict_with_reference(neutral,m.train_x)
        np.testing.assert_array_equal(result['contrast'],np.zeros((len(m.train_x),2)))
        self.assertTrue(np.any(np.abs(result['scores']-mapped_prior_scores(m))>1e-5))

    def test_unsupported_completion_cannot_be_inferred_negative(self):
        from connected.replay import classify_completions
        d=np.array([[-.02,0],[-.01,0]])
        support=np.array([[True,True],[False,True]])
        a=classify_completions(d,support)
        self.assertEqual(a['statuses'],['insufficient','at_reference'])
        self.assertEqual(a['unsupported_fraction'],[.5,0.])
        self.assertFalse(a['stop'])
        b=classify_completions(d,np.array([[False,True],[False,True]]))
        self.assertTrue(b['stop'])

    def test_three_sided_reference_and_domain(self):
        from connected.replay import classify_completions
        a=classify_completions(np.array([[1e-13,.1],[-1e-13,-.1]]),np.ones((2,2),bool))
        self.assertEqual(a['statuses'],['at_reference','ambiguous'])
        self.assertEqual(a['polarity_ambiguity'],[False,True])
        b=classify_completions(np.ones((2,2)),np.ones((2,2),bool),out_of_domain=True)
        self.assertEqual(b['statuses'],['insufficient','insufficient'])
        self.assertTrue(b['stop'])

    def test_uniform_fallback_is_one_joint_channel_for_coarse_and_exact(self):
        from connected.replay import SPACE,Question,AnswerFrequency
        f=AnswerFrequency(np.array([[1,1,1,1],[1,2,2,2]]))
        s=SPACE.reveal(SPACE.initial,Question(1,'exact'),3)
        coarse=f.probabilities(s,Question(2,'coarse')); exact=f.probabilities(s,Question(2,'exact'))
        self.assertTrue(coarse['fallback'])
        np.testing.assert_allclose(coarse['probabilities'],[.4,.2,.4])
        np.testing.assert_allclose(exact['probabilities'],np.full(5,.2))

    def test_activation_dedup_matches_direct_engine_and_evidence(self):
        from connected.replay import CompletionBatch,SPACE
        from connected.budget import predict_with_reference
        b=CompletionBatch(self.model,25.)
        x=np.column_stack([np.full(375,25.),SPACE.worlds])
        direct=predict_with_reference(self.model,x,evidence=True)
        for key in ('scores','neutral_scores','contrast','N','M','n_eff','supported','fallback'):
            np.testing.assert_array_equal(b.points[key],direct[key],err_msg=key)
        np.testing.assert_array_equal(b.unique['Y'][b.inverse],direct['Y'])
        s=b.assess(SPACE.initial)
        np.testing.assert_array_equal(s['contrast_ranges'],np.column_stack([direct['contrast'].min(axis=0),direct['contrast'].max(axis=0)]))

    def test_policy_only_receives_visible_state_and_full_asks_four(self):
        from connected.replay import CompletionBatch,AnswerFrequency,replay_person
        b=CompletionBatch(self.model,25.)
        freq=AnswerFrequency(self.model.train_x[:,1:])
        a=replay_person(b,freq,[1,1,1,1],'adaptive_mixed')
        c=replay_person(b,freq,[3,5,5,5],'adaptive_mixed')
        self.assertEqual(a[0]['question'],c[0]['question'])
        full=replay_person(b,freq,[1,1,1,1],'full_exact')
        self.assertEqual(full[-1]['questions'],4)
        self.assertEqual(full[-1]['exact_questions'],4)
        self.assertEqual(len(b.space.compatible(full[-1]['state'])),1)


if __name__=='__main__':unittest.main()
