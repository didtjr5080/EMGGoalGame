import copy
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from emg_game.ai_features import CONTRACT, EMG_FEATURES, POSE_FEATURES, CausalStream, ClockAlignment, causal_filter, emg_features, pose_features, digest
from emg_game.ai_model import ResearchSession, load_model, predict, personalize, metrics
from emg_game.live import LiveSession, validate_settings


def artifact():
    value=dict(schema='rehab-ridge-rls-v1',contract=copy.deepcopy(CONTRACT),classes=['invalid','valid'],
               rls=dict(initial_covariance=5.,forgetting_factor=1.,freeze_after_calibration=True))
    for key,names in [('emg',EMG_FEATURES),('pose',POSE_FEATURES)]:
        w=np.zeros((len(names)+1,2));w[0]=[-1,1]
        value[key]=dict(features=list(names),mean=[0.]*len(names),scale=[1.]*len(names),weights=w.tolist())
    value['sha256']=digest(value)
    return value


def features(x):
    return dict(emg=[x]*18,pose=[x]*15)


class FeatureTests(unittest.TestCase):
    def signal(self,n=2000):
        t=np.arange(n)/500
        raw=np.column_stack([2000+100*np.sin(2*np.pi*60*t),2000+70*np.sin(2*np.pi*80*t)])
        return t,raw

    def test_stream_batch_equality_and_future_invariance(self):
        t,raw=self.signal()
        stream=CausalStream()
        for stamp,row in zip(t,raw):stream.feed(float(stamp),row)
        grid,filtered,eligible=causal_filter(t,raw)
        live=np.asarray(stream.rows)
        np.testing.assert_allclose(live[:,:3],np.column_stack([grid,filtered]),atol=1e-7)
        np.testing.assert_allclose(stream.features(.6,2.),emg_features(grid,filtered,eligible,.6,2.),rtol=1e-8)
        changed=raw.copy();changed[1500:]+=500
        _,future,_=causal_filter(t,changed)
        np.testing.assert_array_equal(future[:1500],filtered[:1500])

    def test_short_gap_reversal_saturation_and_sample_rate(self):
        with self.assertRaises(ValueError):causal_filter([0,.002],[[2000,2000]]*2)
        s=CausalStream();s.feed(0,[2000,2000])
        for stamp,row in [(.1,[2000,2000]),(0,[2000,2000]),(.002,[0,2000]),(.002,[float('nan'),2000])]:
            with self.assertRaises(ValueError):s.feed(stamp,row)
        s=CausalStream()
        for t in np.arange(400)/100:s.feed(float(t),[2000,2000])
        with self.assertRaisesRegex(ValueError,'rate'):s.features(2.,3.)

    def test_feature_order_and_pose_contract(self):
        self.assertEqual(EMG_FEATURES[:3],['s1_raw_rms_mean','s1_raw_rms_median','s1_raw_rms_p90'])
        self.assertEqual(EMG_FEATURES[-1],'s2_raw_wl_p90')
        t=np.arange(21)/20
        rows=np.column_stack([t,155-90*np.sin(t*np.pi),np.zeros_like(t),np.zeros_like(t)])
        result=pose_features(rows,0,1.001)
        self.assertEqual(len(result),15)
        self.assertAlmostEqual(result[0],0)
        self.assertAlmostEqual(result[2],-5)
        self.assertAlmostEqual(result[3],10)
        self.assertEqual(result[7:],[0.]*8)
        with self.assertRaises(ValueError):pose_features(rows[:2],0,.1)
        with self.assertRaises(ValueError):pose_features(rows[::10],0,1.001)

    def test_clock_rollover_and_invalid_gap(self):
        a=ClockAlignment();a.feed(2**32-1000,100.)
        stamp,uncertainty=a.feed(1000,100.002)
        self.assertAlmostEqual(stamp,100.002)
        self.assertLess(uncertainty,1e-8)
        with self.assertRaises(ValueError):a.feed(1000,100.004)


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.path=self.root/'model.json'
        self.path.write_text(json.dumps(artifact()),encoding='utf-8')
        self.ai=ResearchSession(self.path,self.root/'sessions')
        self.ai.configure(dict(mode='shadow',role='calibration',user='P-test',channel_confirmed=True,research_acknowledged=True))

    def cal(self):
        for n,x in enumerate([-1.,1.]):
            self.ai.add(str(n),n,n+1,features(x),int(x>0))
            self.ai.review(str(n),int(x>0),'reviewer')
        self.ai.freeze()

    def test_hash_schema_feature_order_and_numeric_rejection(self):
        for mutate in [lambda m:m['classes'].reverse(),lambda m:m['emg']['features'].reverse(),lambda m:m['pose']['scale'].__setitem__(0,0)]:
            m=artifact();mutate(m);m.pop('sha256');m['sha256']=digest(m)
            self.path.write_text(json.dumps(m))
            with self.assertRaises(ValueError):load_model(self.path)
        m=artifact();m['emg']['weights'][0][0]=42;self.path.write_text(json.dumps(m))
        with self.assertRaises(ValueError):load_model(self.path)

    def test_class_mapping_and_and(self):
        m=load_model(self.path)
        self.assertEqual(predict(m,features(1))['valid'],1)
        self.assertEqual(predict(m,dict(emg=[1]*18,pose=[-1]*15))['valid'],0)
        with self.assertRaises(ValueError):predict(m,dict(emg=[1]*17,pose=[1]*15))

    def test_rls_is_prior_closed_form_and_scaler_frozen(self):
        m=load_model(self.path);old=copy.deepcopy(m)
        records=[dict(features=features(x),review=dict(label=y)) for x,y in [(-1,0),(1,1),(2,0)]]
        personalized=personalize(m,records)
        z=np.array([np.r_[r['features']['emg'],1] for r in records]);w=np.array(m['emg']['weights'])
        expected=np.linalg.solve(np.eye(19)/5+z.T@z,w/5+z.T@np.eye(2)[[0,1,0]])
        np.testing.assert_allclose(personalized['emg'],expected,atol=1e-12)
        self.assertEqual(m,old)
        with self.assertRaises(ValueError):personalize(m,records[:1])

    def test_missing_pending_one_class_and_frozen_label(self):
        self.ai.add('a',0,1,features(1),1)
        with self.assertRaises(ValueError):self.ai.freeze()
        self.ai.review('a',1,'r')
        with self.assertRaises(ValueError):self.ai.freeze()
        self.ai.add('b',1,2,features(-1),0);self.ai.review('b',0,'r');self.ai.freeze()
        with self.assertRaises(ValueError):self.ai.review('a',0,'r')
        with self.assertRaises(ValueError):self.ai.configure(dict(role='calibration'))

    def test_roles_duplicates_user_separation_and_restart(self):
        self.cal()
        with self.assertRaises(ValueError):self.ai.configure(dict(user='another'))
        with self.assertRaises(ValueError):self.ai.add('0',0,1,features(1),1)
        self.ai.add('eval',3,4,features(1),1)
        self.ai.review('eval',1,'r')
        self.ai.save()
        restored=ResearchSession(self.path,self.root/'sessions')
        with self.assertRaises(ValueError):restored.restore(self.ai.session,'other')
        with self.assertRaises(ValueError):restored.restore('../x','P-test')
        restored.restore(self.ai.session,'P-test')
        np.testing.assert_allclose(restored.personal['emg'],self.ai.personal['emg'])
        self.assertEqual(restored.frozen_ids,['0','1'])
        self.assertEqual(restored.mode,'rules')

    def test_blind_labels_finalize_and_abstention_metrics(self):
        self.cal()
        self.ai.add('e',3,4,features(1),1)
        self.ai.add('gap',4,5,None,None,'gap')
        for row in self.ai.export()['records']:
            if row['role']=='evaluation':self.assertIsNone(row['ridge'])
        with self.assertRaises(ValueError):self.ai.finalize()
        self.ai.review('e',1,'r');self.ai.review('gap',0,'r');self.ai.finalize()
        self.assertEqual(self.ai.report()['ridge']['total'],2)
        self.assertEqual(self.ai.report()['ridge']['abstentions'],1)
        with self.assertRaises(ValueError):self.ai.review('e',0,'r')
        self.assertIsNotNone(self.ai.export()['records'][2]['ridge'])

    def test_scoring_gate_and_invalidated_model(self):
        with self.assertRaises(ValueError):self.ai.configure(dict(mode='ai',role='evaluation'))
        self.cal();self.ai.configure(dict(mode='ai'))
        self.ai.invalidate('reconnected')
        self.assertEqual(self.ai.mode,'rules');self.assertEqual(len(self.ai.records),2)
        with self.assertRaises(ValueError):self.ai.configure(dict(mode='shadow'))
        self.ai.new('new');self.assertIsNone(self.ai.personal)

    def test_malformed_configuration_rejected(self):
        for value in [None, [], 1, 'rules', {'mode':'rules','user':123}, {'mode':'rules','user':None}]:
            with self.assertRaises(ValueError):self.ai.configure(value)

    def test_metrics_empty_single_class(self):
        self.assertIsNone(metrics([],0)['accuracy'])
        self.assertIsNone(metrics([(1,1)],1)['balanced_accuracy'])


class LivePipelineTests(unittest.TestCase):
    def test_artificial_stream_runs_through_live_and_abstains_on_loss(self):
        with tempfile.TemporaryDirectory() as tmp:
            now=[0.];live=LiveSession(Path(tmp)/'settings.json',clock=lambda:now[0])
            model=Path(tmp)/'model.json';model.write_text(json.dumps(artifact()))
            live.research=ResearchSession(model,Path(tmp)/'sessions')
            live.research.configure(dict(mode='shadow',role='evaluation',user='P-stream',channel_confirmed=True,research_acknowledged=True))
            live.settings=validate_settings(dict(port='COM3'));live.connected=True
            live.calibration=dict(rest=dict(angle=155,env=[100,100],trunk=0,upper=0),active=dict(angle=65,env=[500,500]),spans=[400,400])
            for i in range(1200):
                now[0]=i/500
                live.feed_emg([500,2000+100*np.sin(2*np.pi*60*now[0]),500,2000+70*np.sin(2*np.pi*80*now[0])],now[0],.002)
                if i==250:live.control({'action':'start'})
                if i%25==0:
                    angle=155 if now[0]<.6 or now[0]>=1.8 else 155-90*np.sin((now[0]-.6)/1.2*np.pi)
                    live.feed_pose(dict(angle=float(angle),trunk=0,upper=0))
            self.assertGreaterEqual(len(live.research.records),1)
            row=live.research.records[0]
            self.assertIsNone(row['reason'])
            self.assertEqual(len(row['features']['emg']),18)
            self.assertEqual(row['ridge']['valid'],row['ridge']['emg']['label'] & row['ridge']['pose']['label'])
            now[0]+=.05;live.feed_emg([500,2000,500,2000],now[0],.002)
            live.feed_pose(dict(angle=80,trunk=0,upper=0))
            live.feed_pose(None)
            now[0]+=.26
            live.feed_emg([500,2000,500,2000],now[0],.002)
            live.snapshot()
            self.assertEqual(live.mode,'paused')
            self.assertTrue(any(r['reason'] for r in live.research.records))


if __name__=='__main__':unittest.main()
