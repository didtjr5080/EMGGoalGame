import unittest

import numpy as np

from scripts.grip_pose import grip_chains, hand_frame, palm_frame, palm_to_hand, skin_weights, two_bone


class PalmGripTests(unittest.TestCase):
    def source(self):
        roots=[[.044,.135,.005],[.003,.150,-.023],[-.030,.149,-.023],[-.046,.133,-.012],[.047,.064,.026]]
        lengths=[[.056,.042,.029],[.058,.046,.032],[.049,.044,.027],[.049,.034,.017],[.057,.048,.027]]
        result={}
        for name,root,sizes in zip(['index','middle','ring','little','thumb'],roots,lengths):
            chain=[np.array(root)]
            for size in sizes: chain.append(chain[-1]+np.array([0.,size,0.]))
            result[name]=np.array(chain)
        return result

    def test_pair_wraps_opponent_palm_without_stagger_or_stretched_phalanges(self):
        source=self.source()
        for side in [0,1]:
            targets,contacts=grip_chains(source,side)
            origin,basis=palm_frame(side)
            other_origin,other_basis=palm_frame(1-side)
            for name,chain in targets.items():
                np.testing.assert_allclose(chain[0],source[name][0],atol=1e-10)
                np.testing.assert_allclose(np.linalg.norm(np.diff(chain,axis=0),axis=1),
                                           np.linalg.norm(np.diff(source[name],axis=0),axis=1),atol=1e-8)
                self.assertTrue(np.isfinite(chain).all())
                if name!='thumb':
                    np.testing.assert_allclose(chain[:,0],source[name][0,0],atol=1e-10)
                    guide=np.array(contacts[name]['guide'])
                    other=other_basis.T @ (origin+basis@guide-other_origin)
                    self.assertAlmostEqual(other[2],-.030,places=8)
                    # The tips run down the opposing hand, rather than back toward their own palm.
                    distal=basis @ (chain[-1]-chain[-2])
                    self.assertGreater(np.dot(distal,-other_basis[:,1]),0)
                    self.assertLess(contacts[name]['error_m'],.015)
                else:
                    expected=source['index'][0]+np.array([0.,-.010,-.010])
                    guide=np.array(contacts[name]['guide'])
                    other=other_basis.T @ (origin+basis@guide-other_origin)
                    np.testing.assert_allclose(other,expected,atol=1e-10)

    def test_palms_face_each_other_and_wrist_base_is_preserved(self):
        _,left=palm_frame(0);_,right=palm_frame(1)
        np.testing.assert_allclose(left[:,2],-right[:,2],atol=1e-10)
        np.testing.assert_allclose(left[:,1],right[:,1],atol=1e-10)
        for side in [0,1]:
            base=np.array([[0.,-.01,0.],[.02,0.,0.]])
            np.testing.assert_allclose(palm_to_hand(base,side,transition=True),base,atol=1e-10)
            point=np.array([[0.,.10,.02]])
            shaped=palm_to_hand(point,side,transition=True)
            wrist,basis=hand_frame(side);origin,palm=palm_frame(side)
            np.testing.assert_allclose(shaped@basis.T+wrist,point@palm.T+origin,atol=1e-10)

    def test_skin_weights_preserve_the_palm_and_blend_continuously_between_digits(self):
        source=self.source()
        points=np.array([[0.,.01,0.],[.023-.00001,.14,0.],[.023+.00001,.14,0.]])
        weights=skin_weights(points,source)
        self.assertTrue(np.isfinite(weights).all())
        self.assertTrue((weights>=-1e-12).all())
        np.testing.assert_allclose(weights.sum(axis=1),1.,atol=1e-10)
        self.assertAlmostEqual(weights[0,0],1.,places=10)
        self.assertLess(np.linalg.norm(weights[1]-weights[2]),.03)

    def test_unreachable_target_and_parallel_bend_keep_lengths_and_finite_coordinates(self):
        root=np.zeros(3)
        for target in [np.array([0.,2.,0.]),np.array([0.,.001,0.])]:
            joint,end=two_bone(root,target,.05,.03,np.array([0.,1.,0.]))
            self.assertTrue(np.isfinite(joint).all())
            self.assertAlmostEqual(np.linalg.norm(joint-root),.05,places=8)
            self.assertAlmostEqual(np.linalg.norm(end-joint),.03,places=8)


if __name__=='__main__':
    unittest.main()
