import copy
from unittest.mock import patch
import unittest
from rotator.core import DEFAULTS,initial_state,step
from rotator.__main__ import demo_snapshots
from rotator.evaluation import evaluate
NOW=1800000000.

class ExplorationTests(unittest.TestCase):
    def setUp(self):
        self.config=copy.deepcopy(DEFAULTS);self.s=demo_snapshots(NOW);self.state=initial_state(self.config)
    def test_opt_in_allows_insufficient_evidence_with_explicit_label(self):
        self.assertIsNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])
        self.config['exploratory_paper']=True
        event=step(self.state,self.s,self.config,NOW)[0]
        self.assertEqual(event['kind'],'paper_fill')
        self.assertEqual(event['entry_basis'],'unvalidated_exploration')
        self.assertIn('EXPLORATORY',event['reason'])
        self.assertEqual(event['decision_context']['evidence']['status'],'insufficient_evidence')
    def test_exploration_never_bypasses_rejected_evidence(self):
        self.config['exploratory_paper']=True
        with patch('rotator.evidence.history_evidence',return_value=dict(status='rejected',reason='negative validation',samples=40)):
            self.assertIsNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])
    def test_account_signal_pause_and_risk_gates_still_apply(self):
        self.config['exploratory_paper']=True
        for kwargs in (dict(paused=True),dict(running=False)):
            self.assertIsNone(evaluate(self.state,self.s,self.config,NOW,**kwargs)['chosen'])
        self.state['halted']=True
        self.assertIsNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])
        self.state['halted']=False;self.config['entry_score_min']='.99';self.config['entry_return']='.99';self.config['min_recent_return']='.99'
        self.assertIsNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])
