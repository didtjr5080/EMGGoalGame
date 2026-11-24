import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from emg_game.live import LiveSession, StreamParser, HEADER, validate_settings, pose_metrics
from tests.test_emg_game import QuestServerTests


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now=10.
        self.session=LiveSession(Path(self.temp.name)/'settings.json',clock=lambda:self.now)
        self.session.settings=validate_settings({'port':'COM3'})
        self.session.connected=True

    def frame(self,angle=155,env=100,trunk=0,upper=0,dt=.1):
        self.now+=dt
        self.session.feed_emg([env,2000,env,2010])
        self.session.feed_pose(dict(angle=angle,trunk=trunk,upper=upper))

    def calibrate(self):
        self.frame()
        self.session.calibrate('rest')
        for _ in range(32):self.frame()
        self.assertEqual(self.session.phase,'rest_done')
        self.session.calibrate('active')
        for _ in range(32):self.frame(angle=65,env=500)
        self.assertEqual(self.session.phase,'complete')

    def rep(self,trunk=0):
        for angle in [155,145,125,100,80,65,80,100,125,145,155]:
            self.frame(angle=angle,env=500,trunk=trunk)

    def test_calibration_and_server_owned_and_repetitions(self):
        self.calibrate()
        self.session.control({'action':'start'})
        self.rep()
        self.assertEqual(self.session.snapshot()['valid_count'],1)
        self.rep(trunk=35)
        state=self.session.snapshot()
        self.assertEqual((state['valid_count'],state['invalid_count']),(1,1))
        self.assertEqual(state['history'][-1]['pose_valid'],0)
        with self.assertRaises(ValueError):self.session.control({'action':'step','valid':1})
        self.session.control({'action':'reset'})
        self.assertEqual(self.session.snapshot()['valid_count'],0)

    def test_tracking_loss_and_emg_gap_cancel_in_progress_rep(self):
        self.calibrate();self.session.control({'action':'start'})
        self.frame();self.frame(angle=80,env=500)
        self.session.feed_pose(None)
        self.assertEqual(self.session.snapshot()['mode'],'playing')
        self.now+=.26
        self.session.feed_emg([500,2000,500,2010])
        self.assertEqual(self.session.snapshot()['mode'],'paused')
        self.assertIsNone(self.session.cycle)
        self.assertEqual(self.session.valid,0)
        self.assertIn('자세',self.session.cancelled[-1]['reason'])
        self.frame();self.assertEqual(self.session.mode,'playing')
        self.frame();self.frame(angle=80,env=500)
        self.frame(dt=1)
        self.assertEqual(self.session.snapshot()['mode'],'paused')
        self.assertEqual(self.session.valid,0)
        self.assertIn('근전도',self.session.cancelled[-1]['reason'])

    def test_brief_pose_loss_keeps_repetition_without_crediting_the_gap(self):
        self.calibrate();self.session.control({'action':'start'})
        self.frame();self.frame(angle=125,env=500)
        cycle=self.session.cycle
        active=cycle['emg_seconds']
        self.now+=.03
        self.session.feed_pose(None)
        self.assertFalse(self.session.snapshot()['telemetry']['pose_fresh'])
        self.frame(angle=95,env=500,dt=.06)
        self.assertIs(self.session.cycle,cycle)
        self.assertEqual(cycle['emg_seconds'],active)
        for angle in (75,65,80,100,125,155):
            self.frame(angle=angle,env=500)
        self.assertEqual(self.session.valid,1)
        self.assertEqual(self.session.cancelled,[])

    def test_return_frame_also_arms_the_next_repetition(self):
        self.calibrate();self.session.control({'action':'start'})
        self.rep()
        for angle in (125,100,80,65,80,100,125,155):
            self.frame(angle=angle,env=500)
        self.assertEqual(self.session.valid,2)

    def test_no_start_before_calibration_and_signal_loss_during_calibration(self):
        self.frame()
        with self.assertRaises(ValueError):self.session.control({'action':'start'})
        self.session.calibrate('rest')
        self.now+=1
        self.assertEqual(self.session.snapshot()['telemetry']['calibration'],'none')
        self.assertIsNone(self.session.calibration)

    def test_pose_reacquisition_resumes_but_manual_pause_does_not(self):
        self.calibrate();self.session.control({'action':'start'})
        self.frame();self.frame(angle=80,env=500)
        self.session.feed_pose(None)
        self.now+=.26
        self.session.feed_emg([500,2000,500,2010])
        self.assertTrue(self.session.snapshot()['telemetry']['auto_resume'])
        self.frame(angle=80,env=500)
        self.assertEqual(self.session.mode,'playing')
        self.assertIsNone(self.session.cycle)
        self.assertEqual(self.session.valid,0)
        telemetry=self.session.snapshot()['telemetry']
        self.assertTrue(telemetry['waiting_for_extension'])
        self.assertEqual(telemetry['cancelled_count'],1)
        self.frame(angle=155,env=500);self.rep()
        self.assertEqual(self.session.valid,1)
        self.session.feed_pose(None)
        self.session.control({'action':'pause'})
        self.frame()
        self.assertEqual(self.session.mode,'paused')
        self.assertFalse(self.session.auto_resume)

    def test_stale_camera_resumes_after_snapshot_but_emg_gap_cancels_resume(self):
        self.calibrate();self.session.control({'action':'start'})
        for _ in range(6):
            self.now+=.1;self.session.feed_emg([500,2000,500,2010])
        self.assertTrue(self.session.snapshot()['telemetry']['auto_resume'])
        self.frame()
        self.assertEqual(self.session.mode,'playing')
        self.session.feed_pose(None)
        self.now+=1;self.session.feed_emg([500,2000,500,2010]);self.frame()
        self.assertEqual(self.session.mode,'paused')
        self.assertFalse(self.session.auto_resume)

    def test_bad_calibration_and_reconnect_do_not_reuse_old_calibration(self):
        self.frame();self.session.calibrate('rest')
        for _ in range(32):self.frame()
        self.session.calibrate('active')
        for _ in range(32):self.frame(angle=65,env=101)
        self.assertIsNone(self.session.calibration)
        self.assertIn('calibration',self.session.errors)
        self.session.close()
        self.assertFalse(self.session.snapshot()['telemetry']['ready'])

    def test_parser_profile_range_rollover_and_reboot(self):
        parser=StreamParser()
        self.assertIsNone(parser.parse('boot log'))
        self.assertIsNone(parser.parse(HEADER))
        self.assertEqual(parser.parse('4294967000,100,2000,100,2000'),[100,2000,100,2000])
        self.assertIsNotNone(parser.parse('1704,100,2000,100,2000'))
        self.assertIsNone(parser.parse('3704,5000,1,1,1'))
        with self.assertRaises(ValueError):parser.parse('999999,100,2000,100,2000')
        with self.assertRaises(ValueError):parser.parse(HEADER)
        with self.assertRaises(ValueError):StreamParser().parse('time_us,env,raw')

    def test_installed_v3_forearm_header_keeps_env_raw_channel_order(self):
        parser=StreamParser()
        self.assertIsNone(parser.parse('time_us,biceps_env,biceps_raw,triceps_env,triceps_raw'))
        self.assertEqual(parser.parse('1023279,705,1762,0,1771'),[705,1762,0,1771])
        with self.assertRaises(ValueError):parser.parse(HEADER)
        with self.assertRaises(ValueError):StreamParser().parse('time_us,biceps_raw,biceps_env,triceps_raw,triceps_env')

    def test_failed_active_calibration_keeps_tracking_and_allows_retry(self):
        self.frame();self.session.calibrate('rest')
        for _ in range(32):self.frame()
        self.session.calibrate('active')
        for _ in range(32):self.frame(angle=145,env=110)
        state=self.session.snapshot()
        self.assertIn('CH1 수축 신호 부족',state['telemetry']['errors']['calibration'])
        self.assertIn('팔꿈치 굽힘 부족',state['telemetry']['errors']['calibration'])
        self.assertTrue(state['telemetry']['fresh'])
        self.assertEqual(state['telemetry']['angle'],145)
        with self.assertRaises(ValueError):self.session.control({'action':'start'})
        self.session.calibrate('active')
        self.assertNotIn('calibration',self.session.errors)
        for _ in range(32):self.frame(angle=65,env=500)
        self.assertEqual(self.session.phase,'complete')

    def test_settings_validation(self):
        for value in [dict(port='COM3',camera=True),dict(port='../../private'),dict(port='COM3',activation=float('nan')),dict(port='COM3',model_path='x')]:
            with self.assertRaises(ValueError):validate_settings(value)

    def test_pose_geometry_uses_camera_aspect_and_rejects_hidden_joints(self):
        from types import SimpleNamespace
        rows=[SimpleNamespace(x=.5,y=.5,visibility=1.,presence=1.) for _ in range(33)]
        for index,x,y in [(12,.5,.2),(14,.5,.4),(16,.7,.4),(24,.5,.8)]:
            rows[index].x,rows[index].y=x,y
        self.assertAlmostEqual(pose_metrics(rows,640,480,'right')['angle'],90.)
        rows[14].visibility=.1
        self.assertIsNone(pose_metrics(rows,640,480,'right'))


class LiveAPITests(QuestServerTests):
    def test_live_mode_requires_calibration_and_cannot_fake_a_rep(self):
        token=json.loads(self.call('/api/bootstrap')[1])['token']
        headers={'Content-Type':'application/json','X-Quest-Token':token}
        _,body=self.call('/api/settings',{'mode':'live'},headers)
        self.assertEqual(json.loads(body)['source'],'live')
        from urllib.error import HTTPError
        for payload in [{'action':'start'},{'action':'advance','valid':1}]:
            with self.assertRaises(HTTPError) as error:self.call('/api/control',payload,headers)
            self.assertEqual(error.exception.code,400)
        with self.assertRaises(HTTPError) as error:
            self.call('/api/live/control',{'action':'disconnect'})
        self.assertEqual(error.exception.code,403)
        with patch('emg_game.server.devices',return_value={'ports':[],'error':None}):
            self.assertEqual(json.loads(self.call('/api/devices')[1])['ports'],[])
        self.call('/api/settings',{'mode':'replay'},headers)
        self.assertEqual(json.loads(self.call('/api/state')[1])['source'],'replay')


if __name__=='__main__':unittest.main()
