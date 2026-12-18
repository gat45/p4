import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import unittest
import numpy as np
import transformer as tr
from . import llm_jepa as j

class Tests(unittest.TestCase):
    def test_tied_gradient(self):
        P=tr.init_params(19,5,d=8,L=1,H=2,F=12,seed=8)
        cfg=(5,8,1,2,12)
        x=np.array([[1,2,3,4],[5,6,7,8]])
        y=np.array([[9,10,11,0],[12,13,0,0]])
        ix=np.array([3,3]);iy=np.array([2,1])
        rng=np.random.default_rng(42)
        loss,g=j.auxiliary(P,x,ix,y,iy,cfg,.5)
        def obj():
            return .5*j.cosine_pair(j.last(P,x,ix,cfg),j.last(P,y,iy,cfg))[0]
        self.assertAlmostEqual(loss,obj(),places=6)
        for k in ["Wq_0","W2_0","wte","lnfg","lnfb","wpe"]:
            base=P[k];d=rng.normal(size=base.shape).astype(np.float32);d/=np.linalg.norm(d);eps=.001
            P[k]=base+eps*d;plus=obj()
            P[k]=base-eps*d;minus=obj();P[k]=base
            self.assertLess(abs(float((g[k]*d).sum())-(plus-minus)/(2*eps)),.0005,k)
        self.assertGreater(float(np.linalg.norm(g["wte"])),0.)
    def test_hidden_objective_invalid(self):
        P=tr.init_params(19,5,d=8,L=1,H=2,F=12,seed=8)
        x=np.array([[1,2,3,4]]);cfg=(5,8,1,2,12)
        with self.assertRaises(ValueError):tr.loss_and_grad(P,x,x,*cfg,hidden_objective=lambda h:(0.,np.zeros(1)))
        with self.assertRaises(ValueError):tr.loss_and_grad(P,x,x,*cfg,language_weight=-1)
        with self.assertRaises(ValueError):j.cosine_pair(np.zeros((1,2)),np.ones((1,2)))
    def test_causal_padding_invariant(self):
        P=tr.init_params(19,5,d=8,L=1,H=2,F=12,seed=8)
        cfg=(5,8,1,2,12)
        a=j.last(P,np.array([[1,2,0,0]]),np.array([1]),cfg)
        b=j.last(P,np.array([[1,2,4,5]]),np.array([1]),cfg)
        self.assertTrue(np.allclose(a,b,atol=1e-6))
    def test_fixture_partition(self):
        for phrases in j.FIXTURE.values():self.assertEqual(len(set(phrases)),12)
        texts=[x for phrases in j.FIXTURE.values() for x in phrases]
        self.assertEqual(len(set(texts)),len(texts))
if __name__=="__main__":unittest.main(verbosity=2)
