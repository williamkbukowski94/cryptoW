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
    def test_insufficient_history_never_requires_opt_in(self):
        self.assertIsNotNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])
        self.config['exploratory_paper']=False
        event=step(self.state,self.s,self.config,NOW)[0]
        self.assertEqual(event['kind'],'paper_fill')
        self.assertEqual(event['entry_basis'],'current_signals_unvalidated')
        self.assertIn('diagnostic only',event['reason'])
        self.assertEqual(event['decision_context']['evidence']['status'],'insufficient_evidence')
    def test_rejected_evidence_is_informational_only(self):
        self.config['exploratory_paper']=True
        with patch('rotator.evidence.history_evidence',return_value=dict(status='rejected',reason='negative validation',samples=40)):
            self.assertIsNotNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])
    def test_account_signal_pause_and_risk_gates_still_apply(self):
        self.config['exploratory_paper']=True
        for kwargs in (dict(paused=True),dict(running=False)):
            self.assertIsNone(evaluate(self.state,self.s,self.config,NOW,**kwargs)['chosen'])
        self.state['halted']=True
        self.assertIsNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])
        self.state['halted']=False;self.config['entry_score_min']='.99';self.config['entry_return']='.99';self.config['min_recent_return']='.99'
        self.assertIsNone(evaluate(self.state,self.s,self.config,NOW)['chosen'])

    def test_diagnostics_failure_does_not_stop_signals(self):
        with patch('rotator.evidence.history_evidence',side_effect=RuntimeError('diagnostic unavailable')):
            report=evaluate(self.state,self.s,self.config,NOW)
            self.assertIsNotNone(report['chosen'])
            self.assertEqual(report['best']['profit_scenario']['status'],'diagnostic_error')
            self.assertTrue(report['best']['profit_scenario']['diagnostic_only'])
