import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from emg_game.live import LiveSession,validate_settings
from emg_game.ai_model import ResearchSession
from tests.test_live_ai import artifact


class ScoringTests(unittest.TestCase):
    def exercise(self,mode,role='evaluation',aligned=True,glitch=False):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name);path=root/'ai.json';path.write_text(json.dumps(artifact()))
        now=[0.];live=LiveSession(root/'settings.json',clock=lambda:now[0])
        live.research=ResearchSession(path,root/'sessions')
        live.research.configure(dict(mode='shadow',role=role,user='P-score',channel_confirmed=True,research_acknowledged=True))
        if mode=='ai':
            personal={key:np.zeros((n+1,2)) for key,n in [('emg',18),('pose',15)]}
            for w in personal.values():w[-1,0]=1
            live.research.personal=personal
            live.research.configure(dict(mode='ai'))
        live.settings=validate_settings(dict(port='COM3'));live.connected=True
        live.calibration=dict(rest=dict(angle=155,env=[100,100],trunk=0,upper=0),active=dict(angle=65,env=[500,500]),spans=[400,400])
        for i in range(1150):
            now[0]=i/500
            row=[500,2000+100*np.sin(2*np.pi*60*now[0]),500,2000+70*np.sin(2*np.pi*80*now[0])]
            if glitch and i==550:row[1]=0
            live.feed_emg(row,now[0] if aligned else None,.002 if aligned else None)
            if i==250:live.control({'action':'start'})
            if i%25==0:
                angle=155 if now[0]<.6 or now[0]>=1.8 else 155-90*np.sin((now[0]-.6)/1.2*np.pi)
                live.feed_pose(dict(angle=float(angle),trunk=0,upper=0))
        return live

    def test_shadow_uses_rule_points_while_ai_uses_personal_prediction(self):
        shadow=self.exercise('shadow');self.assertEqual(shadow.valid,1)
        ai=self.exercise('ai');self.assertEqual((ai.valid,ai.invalid),(0,1))
        self.assertEqual(ai.research.records[0]['rules'],1)
        self.assertEqual(ai.research.records[0]['rls']['valid'],0)

    def test_calibration_never_scores_and_abstentions_never_become_invalid(self):
        cal=self.exercise('shadow','calibration');self.assertEqual((cal.valid,cal.invalid),(0,0))
        ai=self.exercise('ai',aligned=False)
        self.assertEqual((ai.valid,ai.invalid),(0,0));self.assertIsNone(ai.history[-1]['valid'])
        self.assertIn('alignment',ai.research.records[0]['reason'])

    def test_transient_raw_fault_invalidates_the_whole_ai_repetition(self):
        live=self.exercise('ai',glitch=True)
        self.assertEqual((live.valid,live.invalid),(0,0))
        self.assertIn('saturation',live.research.records[0]['reason'])

    def test_tracking_loss_duplicate_cancel_is_idempotent(self):
        live=self.exercise('shadow');live.cycle={'start':1.};live.ai_cancel('first');live.ai_cancel('second')
        self.assertEqual(sum(r['reason']=='first' for r in live.research.records),1)
        self.assertFalse(any(r['reason']=='second' for r in live.research.records))
