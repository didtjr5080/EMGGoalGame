"""Recorded model events, authoritative quest progress and localhost API protections."""

import copy
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


from emg_game.game_data import MODEL, POLICY, VARIANT, load_package, validate_data
from emg_game.server import IMAGE_PATHS, UI_VERSION, Quest, QuestError, make_server
from emg_game.common import ContractError, file_info

def write_json(path, value):
    Path(path).write_text(json.dumps(value),encoding="utf-8")


def fixture():
    def event(key,emg,pose,reference):
        return {'id':key,'session_id':'S','attempt_id':key,'duration_s':2.,'emg_valid':emg,'pose_valid':pose,
                'valid':emg & pose,'reference_valid':reference,'rms1':20.,'rms2':30.,'angles':[[0.,150.],[1.,50.],[1.9,157.]]}
    return {'schema_version':1,'policy':copy.deepcopy(POLICY),
            'metrics':{'training_mean_accuracy':.656,'test_accuracy':.88,'person_mean_accuracy':.843,'invalid_recall':.837,'normal_false_reject_rate':.104},
            'participants':[{'group':'P03','name':'test person','events':[
                event('A1',0,1,1),event('A2',1,1,0),event('A3',1,1,1)]}]}


class QuestTests(unittest.TestCase):
    def test_streak_is_server_owned_survives_history_limit_and_resets(self):
        data=fixture()
        template=data['participants'][0]['events'][1]
        data['participants'][0]['events']=[{**template,'id':f'R{i}','attempt_id':f'R{i}'} for i in range(18)]
        data['participants'][0]['events'][-1].update(valid=0,pose_valid=0)
        quest=Quest(data)
        quest.control({'action':'configure','goal':50})
        for cursor in range(17):
            payload={'action':'step','expected_cursor':cursor,'generation':quest.generation}
            snapshot=quest.control(payload)
            self.assertEqual(snapshot['streak'],cursor+1)
            self.assertEqual(quest.control(payload),snapshot)
        self.assertEqual(len(snapshot['history']),16)
        self.assertEqual(snapshot['best_streak'],17)
        snapshot=quest.control({'action':'step','expected_cursor':17,'generation':quest.generation})
        self.assertEqual((snapshot['streak'],snapshot['best_streak']),(0,17))
        self.assertEqual(snapshot['mode'],'exhausted')
        self.assertEqual(len(quest.export().decode('utf-8-sig').splitlines()),19)
        self.assertEqual(quest.control({'action':'reset'})['best_streak'],0)

    def test_circumference_configuration_is_removed_without_mutating_state(self):
        quest=Quest(fixture())
        before=quest.snapshot()
        with self.assertRaises(QuestError):
            quest.control({'action':'configure','goal_mode':'auto','arm_circumference_cm':35})
        self.assertEqual(quest.snapshot(),before)
        self.assertEqual(quest.control({'action':'configure','goal':7})['goal'],7)

    def test_only_model_and_increments_and_retries_are_idempotent(self):
        quest=Quest(validate_data(fixture()))
        quest.control({'action':'configure','group':'P03','goal':2})
        quest.control({'action':'start'})
        request={'action':'advance','expected_cursor':0,'generation':quest.generation}
        state=quest.control(request)
        self.assertEqual((state['valid_count'],state['invalid_count']),(0,1))
        self.assertEqual(quest.control(request),state)
        state=quest.control({'action':'advance','expected_cursor':1,'generation':quest.generation})
        self.assertEqual(state['valid_count'],1)  # reference=0 is never used to award or reject a rep.
        state=quest.control({'action':'advance','expected_cursor':2,'generation':quest.generation})
        self.assertEqual(state['mode'],'complete')
        self.assertEqual(state['valid_count'],2)
        self.assertIn('A1',quest.export().decode('utf-8-sig'))

    def test_pause_reset_and_stale_generation_do_not_award_progress(self):
        quest=Quest(fixture())
        with self.assertRaises(QuestError):
            quest.control({'action':'advance','expected_cursor':0,'generation':quest.generation})
        quest.control({'action':'start'})
        quest.control({'action':'pause'})
        with self.assertRaises(QuestError):
            quest.control({'action':'advance','expected_cursor':0,'generation':quest.generation})
        old=quest.generation
        quest.control({'action':'reset'})
        with self.assertRaises(QuestError):
            quest.control({'action':'step','expected_cursor':0,'generation':old})
        with self.assertRaises(QuestError):
            quest.control({'action':'configure','goal':True})
        with self.assertRaises(QuestError):
            quest.control({'action':'step','expected_cursor':0,'generation':quest.generation,'valid':1})
        self.assertEqual(quest.cursor,0)

    def test_goal_above_available_valids_ends_without_fabricated_progress(self):
        quest=Quest(fixture())
        for cursor in range(3):
            quest.control({'action':'step','expected_cursor':cursor,'generation':quest.generation})
        self.assertEqual(quest.mode,'exhausted')
        self.assertEqual(quest.valid,2)

    def test_package_contract_and_source_selection_reject_invalid_and(self):
        data=fixture()
        data['participants'][0]['events'][0]['valid']=1
        with self.assertRaises(ContractError):
            validate_data(data)



class QuestServerTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        write_json(self.root/'replay.json',fixture())
        write_json(self.root/'manifest.json',{'schema_version':1,'policy':POLICY,'replay_hash':file_info(self.root/'replay.json')})
        self.server=make_server(self.root,0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.base=f'http://127.0.0.1:{self.server.server_port}'
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def call(self,path,body=None,headers=None):
        request=Request(self.base+path,data=None if body is None else json.dumps(body).encode(),headers=headers or {})
        with urlopen(request,timeout=3) as response:
            return response.status,response.read()

    def test_auth_static_whitelist_and_server_decision(self):
        _,body=self.call('/api/bootstrap')
        token=json.loads(body)['token']
        self.assertEqual(self.call('/')[0],200)
        with self.assertRaises(HTTPError) as error:
            self.call('/api/control',{'action':'start'},{'Content-Type':'application/json'})
        self.assertEqual(error.exception.code,403)
        headers={'Content-Type':'application/json','X-Quest-Token':token}
        with self.assertRaises(HTTPError) as error:
            self.call('/api/control',{'action':'start'},{**headers,'Origin':'https://example.invalid'})
        self.assertEqual(error.exception.code,403)
        with self.assertRaises(HTTPError) as error:
            self.call('/api/state',headers={'Host':'example.invalid'})
        self.assertEqual(error.exception.code,403)
        _,body=self.call('/api/control',{'action':'start'},headers)
        state=json.loads(body)
        _,body=self.call('/api/control',{'action':'advance','expected_cursor':0,'generation':state['generation']},headers)
        self.assertEqual(json.loads(body)['valid_count'],0)
        with self.assertRaises(HTTPError) as error:
            self.call('/api/score',{'points':1000},headers)
        self.assertEqual(error.exception.code,404)
        with self.assertRaises(HTTPError) as error:
            self.call('/../emg_game_config.json')
        self.assertEqual(error.exception.code,404)

    def test_modified_replay_hash_is_rejected(self):
        (self.root/'replay.json').write_text('{}')
        with self.assertRaises(ContractError):
            load_package(self.root)

    def test_local_artwork_routes_and_removed_goal_api(self):
        for path in IMAGE_PATHS:
            status,body=self.call(path)
            self.assertEqual(status,200)
            self.assertTrue(body.startswith(b'\x89PNG\r\n\x1a\n'))
        for route in ('/arena3d.mjs','/imported_model.mjs','/arm_model.mjs','/arena_style.mjs','/vendor/three.module.mjs','/vendor/three.core.mjs'):
            self.assertEqual(self.call(route+'?v='+UI_VERSION)[0],200)
            with urlopen(self.base+route,timeout=3) as response:
                self.assertIn('javascript',response.headers['Content-Type'])
        asset_path=Path(__file__).resolve().parents[1]/'emg_game/static/models/quest_asset/manifest.json'
        if asset_path.is_file():
            with urlopen(self.base+'/models/quest_asset/manifest.json',timeout=10) as response:
                self.assertIn('application/json',response.headers['Content-Type'])
                asset=json.load(response)
                self.assertEqual(asset['schema'],'quest-imported-arms-v1')
                self.assertEqual(len(asset['textures']),4)
            with urlopen(self.base+asset['binary'],timeout=10) as response:
                self.assertIn('application/octet-stream',response.headers['Content-Type'])
                self.assertEqual(response.read(8),b'EMGARM01')
            for route in asset['textures'].values():
                with urlopen(self.base+route,timeout=10) as response:
                    self.assertIn('image/png',response.headers['Content-Type'])
                    self.assertEqual(response.read(8),b'\x89PNG\r\n\x1a\n')
        else:
            with self.assertRaises(HTTPError) as error:
                self.call('/models/quest_asset/manifest.json')
            self.assertEqual(error.exception.code,404)
        with self.assertRaises(HTTPError) as error:
            self.call('/models/../server.py')
        self.assertEqual(error.exception.code,404)
        _,page=self.call('/')
        self.assertNotIn(b'armCircumference',page)
        self.assertNotIn(b'goalMode',page)
        self.assertIn(b'id="arena3d"',page)
        self.assertIn(b'type="module"',page)
        self.assertNotIn(b'https://www.artec3d.com/ko/3d-models/arm',page)
        _,bootstrap=self.call('/api/bootstrap')
        bootstrap=json.loads(bootstrap)
        self.assertEqual(bootstrap['ui_version'],UI_VERSION)
        self.assertNotIn('goal_model',bootstrap)
        headers={'Content-Type':'application/json','X-Quest-Token':bootstrap['token']}
        for route in ('/images/sources.json','/images/../server.py','/images/parts/not_allowed.png','/images/parts/left_hand.png','/images/parts/left_hand.svg','/images/parts/engraved_hand.png','/images/poses/neutral.png','/images/rig/anatomy.png','/arena.js','/joint_rig.js','/vendor/../server.py','/models/scanned_grip.json','/models/quest_asset/../server.py','/asset/base.obj'):
            with self.assertRaises(HTTPError) as error:
                self.call(route)
            self.assertEqual(error.exception.code,404)
        with self.assertRaises(HTTPError) as error:
            self.call('/api/goal',{'arm_circumference_cm':35},headers)
        self.assertEqual(error.exception.code,404)


