import json
from pathlib import Path
import unittest
import numpy as np
from emg_game.ai_model import load_model,predict,personalize


class PortabilityTests(unittest.TestCase):
    def test_training_and_runtime_prediction_agree_for_global_and_rls(self):
        root=Path(__file__).resolve().parents[1]
        reference=json.loads((root/'models/live_ai_reference.json').read_text())
        model=load_model(root/'models/live_ai.json')
        self.assertEqual(reference['artifact_sha256'],model['sha256'])
        records=[dict(features=f,review=dict(label=y)) for f,y in zip(reference['calibration_features'],reference['calibration_labels'])]
        personal=personalize(model,records)
        for case in reference['cases']:
            for key,weights in [('global_prediction',None),('personal_prediction',personal)]:
                result=predict(model,case['features'],weights)
                self.assertEqual(result['valid'],case[key]['valid'])
                for branch in ('emg','pose'):
                    np.testing.assert_allclose(result[branch]['scores'],case[key][branch]['scores'],rtol=1e-8,atol=1e-8)
                    self.assertEqual(result[branch]['label'],case[key][branch]['label'])
