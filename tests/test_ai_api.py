import json
from pathlib import Path
import tempfile
from unittest.mock import patch
from urllib.error import HTTPError
from tests.test_emg_game import QuestServerTests
from tests.test_live_ai import artifact, features
from emg_game.ai_model import ResearchSession


class AIAPITests(QuestServerTests):
    def test_token_mode_gate_review_freeze_export_and_restore(self):
        server=self.server
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'model.json';path.write_text(json.dumps(artifact()))
            server.live.research=ResearchSession(path,Path(tmp)/'sessions')
            ai=server.live.research
            token=json.loads(self.call('/api/bootstrap')[1])['token']
            headers={'Content-Type':'application/json','X-Quest-Token':token}
            def post(payload):return json.loads(self.call('/api/ai/control',payload,headers)[1])
            with self.assertRaises(HTTPError) as error:self.call('/api/ai/control',{'action':'freeze'})
            self.assertEqual(error.exception.code,403)
            self.call('/api/settings',{'mode':'live'},headers)
            post(dict(action='configure',settings=dict(user='P-api',mode='shadow',role='calibration',channel_confirmed=True,research_acknowledged=True)))
            for i,x in enumerate([-1,1]):
                ai.add(str(i),i,i+1,features(x),int(x>0))
                post(dict(action='review',id=str(i),label=int(x>0),reviewer='r'))
            post(dict(action='freeze'))
            self.assertTrue(ai.personal is not None)
            ai.add('eval',4,5,features(1),1)
            output=json.loads(self.call('/api/ai/export')[1])
            self.assertIsNone(output['records'][-1]['ridge'])
            post(dict(action='review',id='eval',label=1,reviewer='r'))
            post(dict(action='finalize'));post(dict(action='save'))
            self.assertEqual(ai.report()['ridge']['accuracy'],1.)
            session=ai.session
            post(dict(action='new',user='P-other'))
            with self.assertRaises(HTTPError):post(dict(action='restore',session=session,user='P-other'))
            post(dict(action='restore',session=session,user='P-api'))
            server.live.mode='playing'
            with self.assertRaises(HTTPError):post(dict(action='clear'))
            server.live.mode='paused'
