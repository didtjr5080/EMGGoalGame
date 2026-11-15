import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from emg_game.common import pose_model_path

from emg_game.desktop import verify_bundle
from emg_game.game_data import POLICY
from emg_game.common import file_info


class DesktopBundleTests(unittest.TestCase):
    def test_pose_model_uses_executable_directory_when_frozen(self):
        with patch('sys.frozen', True, create=True), patch('sys.executable', str(Path.cwd()/'한글 폴더'/'REHAB_QUEST.exe')):
            self.assertEqual(pose_model_path(), Path.cwd()/'한글 폴더'/'models'/'pose_landmarker_lite.task')

    def fixture(self,root):
        replay=root/'bundled_replay';replay.mkdir(parents=True)
        data={'schema_version':1,'policy':POLICY,
              'metrics':{key:.5 for key in ['training_mean_accuracy','test_accuracy','person_mean_accuracy','invalid_recall','normal_false_reject_rate']},
              'participants':[{'group':'P03','name':'fixture','events':[{'id':'E1','attempt_id':1,
                'duration_s':1.,'valid':1,'emg_valid':1,'pose_valid':1,'reference_valid':1,
                'rms1':2.,'rms2':3.,'angles':[[0.,90.]]}]}]}
        (replay/'replay.json').write_text(json.dumps(data),encoding='utf-8')
        manifest={'schema_version':1,'policy':POLICY,'replay_hash':file_info(replay/'replay.json')}
        (replay/'manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
        asset=root/'emg_game/static/models/quest_asset/manifest.json';asset.parent.mkdir(parents=True)
        asset.write_text(json.dumps({'schema':'quest-imported-arms-v1','triangle_count':3}),encoding='utf-8')
        files={p.relative_to(root).as_posix():file_info(p) for p in [replay/'replay.json',replay/'manifest.json',asset]}
        bundle={'format':'rep-quest-windows-v1','ui_version':'fixture','files':files}
        (root/'bundle_manifest.json').write_text(json.dumps(bundle),encoding='utf-8')
        return bundle

    def test_bundle_is_independent_of_original_workspace_and_detects_changed_resources(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'another-computer';root.mkdir()
            self.fixture(root)
            result=verify_bundle(root)
            self.assertEqual(result['repetitions'],1)
            self.assertEqual(result['triangles'],3)
            (root/'bundled_replay/replay.json').write_text('{}',encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'missing or changed'):verify_bundle(root)

    def test_bundle_manifest_cannot_read_outside_the_bundle(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)/'bundle';root.mkdir();bundle=self.fixture(root)
            bundle['files']['../outside.json']={'bytes':0,'sha256':'invalid'}
            (root/'bundle_manifest.json').write_text(json.dumps(bundle),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'missing or changed'):verify_bundle(root)


if __name__=='__main__':unittest.main()
