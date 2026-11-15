import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

from emg_game.asset_model import bind_weights, obj_data, prepare


OBJ='''v -.5 .1 0
v -.8 .5 0
v -.4 .55 0
v .5 .1 0
v .8 .5 0
v .4 .55 0
v 0 .8 0
v .05 .85 0
v -.05 .85 0
vt 0 0
vt 1 0
vt 0 1
vn 0 0 1
o left
f 1/1/1 2/2/1 3/3/1
f 1/2/1 3/1/1 2/3/1
o right
f 4/1/1 5/2/1 6/3/1
o grip
f -3/1/1 -2/2/1 -1/3/1
'''


class UserAssetTests(unittest.TestCase):
    def fixture(self,root):
        asset=root/'asset'/'example';asset.mkdir(parents=True)
        (asset/'base.obj').write_text(OBJ,encoding='utf-8')
        textures={key:key+'.png' for key in ['map','normalMap','roughnessMap','metalnessMap']}
        for name in textures.values(): (asset/name).write_bytes(b'\x89PNG\r\n\x1a\nfixture')
        config={'source':'asset/example/base.obj','textures':textures,'scale':.8,'floor_y':.98,
                'source_elbows':[[-.5,.1,-.02],[.5,.1,-.02]],
                'source_shoulders':[[-.92,.65,-.02],[.92,.65,-.02]],
                'source_wrists':[[-.105,.72,.04],[.105,.72,.04]],
                'source_grip':[0.,.87,.06],'arm_objects':['left','right']}
        path=root/'config.json';path.write_text(json.dumps(config),encoding='utf-8')
        return path,config

    def test_obj_preserves_uv_seams_negative_indices_and_rigid_grip(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);_,config=self.fixture(root)
            p,n,uv,indices,rigid,objects,fixed=obj_data(root/config['source'],config['arm_objects'])
            self.assertEqual(len(p),12)
            self.assertEqual(len(indices),12)
            self.assertEqual(int(rigid.sum()),3)
            self.assertEqual(objects,['left','right','grip'])
            np.testing.assert_allclose(np.linalg.norm(n,axis=1),1.)
            weights,bones=bind_weights(p,rigid,config)
            np.testing.assert_allclose(weights.sum(axis=1),1.)
            np.testing.assert_allclose(weights[rigid,1],1.)
            self.assertTrue((bones[:,1]==1).all())
            anchors=np.asarray([config['source_shoulders'][0],config['source_wrists'][0]])
            anchor_weights,_=bind_weights(anchors,np.zeros(2,dtype=bool),config)
            np.testing.assert_allclose(anchor_weights[:,1],[0.,1.])

    def test_prepare_caches_inputs_and_rebuilds_after_texture_change_without_touching_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,config=self.fixture(root);output=root/'prepared'
            manifest=prepare(path,output,root);original=(root/config['source']).read_bytes()
            data=json.loads(manifest.read_text(encoding='utf-8'))
            self.assertEqual(data['schema'],'quest-imported-arms-v1')
            binary=(output/'model.bin').read_bytes();self.assertEqual(binary[:8],b'EMGARM01')
            self.assertEqual(len(binary),data['binary_bytes'])
            attribute=data['attributes']['skinWeight']
            weights=np.frombuffer(binary,dtype='<f4',offset=attribute['offset'],count=attribute['count']*4).reshape(-1,4)
            self.assertTrue((weights[:,1]==1).sum()>=data['rigid_grip_vertices'])
            before=manifest.stat().st_mtime_ns
            prepare(path,output,root);self.assertEqual(manifest.stat().st_mtime_ns,before)
            texture=root/'asset/example/map.png';texture.write_bytes(texture.read_bytes()+b'changed')
            prepare(path,output,root)
            updated=json.loads(manifest.read_text(encoding='utf-8'))
            self.assertNotEqual(updated['inputs']['map'],data['inputs']['map'])
            self.assertEqual((root/config['source']).read_bytes(),original)

    def test_face_guard_does_not_freeze_rigid_forearms(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);_,config=self.fixture(root)
            config['deform_y_range']=[.4,.55]
            points=np.array([[-.5,.7,.04],[-.05,.6,.04],[-.1,.4,.04]])
            rigid=np.array([False,True,False])
            weights,_=bind_weights(points,rigid,config)
            self.assertEqual(weights[0,1],0.)
            self.assertEqual(weights[1,1],1.)
            self.assertTrue(np.isfinite(weights).all())

    def test_full_body_objects_stay_fixed_while_grip_moves(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,config=self.fixture(root)
            obj=root/config['source']
            obj.write_text(OBJ+'o body\nf 7/1/1 8/2/1 9/3/1\n',encoding='utf-8')
            config.update(fixed_objects=['body'],has_body=True)
            path.write_text(json.dumps(config),encoding='utf-8')
            p,n,uv,indices,rigid,objects,fixed=obj_data(obj,config['arm_objects'],config['fixed_objects'])
            self.assertEqual(int(fixed.sum()),3)
            self.assertEqual(int(rigid.sum()),3)
            weights,_=bind_weights(p,rigid,config,fixed)
            np.testing.assert_allclose(weights[fixed,1],0.)
            np.testing.assert_allclose(weights[rigid,1],1.)
            manifest=json.loads(prepare(path,root/'prepared',root).read_text(encoding='utf-8'))
            self.assertEqual(manifest['fixed_body_vertices'],3)
            self.assertTrue(manifest['layout']['has_body'])
            with self.assertRaisesRegex(ValueError,'missing'):
                obj_data(obj,config['arm_objects'],['missing-body'])

    def test_missing_uv_or_escape_from_asset_folder_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);path,config=self.fixture(root)
            obj=root/config['source'];obj.write_text(OBJ.replace('1/1/1','1//1'),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'UVs'): obj_data(obj,config['arm_objects'])
            config['source']='outside.obj';path.write_text(json.dumps(config),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'inside asset'): prepare(path,root/'prepared',root)


if __name__=='__main__': unittest.main()
