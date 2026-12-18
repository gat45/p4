import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import unittest
import numpy as np
import transformer as tr
from . import jepa_retention as r

class Tests(unittest.TestCase):
    def test_contrastive_derivative(self):
        rng=np.random.default_rng(42);a=rng.normal(size=(4,6));b=rng.normal(size=(3,6));labels=np.array([0,0,1,2])
        loss,ga,gb=r.contrastive(a,b,labels)
        for obj,g in ((a,ga),(b,gb)):
            d=rng.normal(size=obj.shape);d/=np.linalg.norm(d);eps=1e-5
            obj+=eps*d;plus=r.contrastive(a,b,labels)[0]
            obj-=2*eps*d;minus=r.contrastive(a,b,labels)[0]
            obj+=eps*d
            self.assertAlmostEqual((plus-minus)/(2*eps),float((g*d).sum()),places=5)
        self.assertTrue(np.isfinite(loss))
        # Same class is never a negative duplicate; one column per distinct class.
        self.assertGreater(loss,0)
        with self.assertRaises(ValueError):r.contrastive(a,b,np.array([0,0,1,9]))
    def test_tied_contrastive_gradient(self):
        P=tr.init_params(19,5,d=8,L=1,H=2,F=12,seed=8);cfg=(5,8,1,2,12)
        x=np.array([[1,2,3,4],[5,6,7,8]]);y=np.array([[9,10,11,0],[12,13,0,0]]);ix=np.array([3,3]);iy=np.array([2,1]);labels=np.array([0,1])
        rng=np.random.default_rng(9);loss,g=r.aux_contrastive(P,x,ix,y,iy,labels,cfg,.3)
        def obj():return .3*r.contrastive(r.old.last(P,x,ix,cfg),r.old.last(P,y,iy,cfg),labels)[0]
        self.assertAlmostEqual(loss,obj(),places=6)
        for k in ["Wq_0","W2_0","wte","lnfg"]:
            v=P[k];d=rng.normal(size=v.shape).astype(np.float32);d/=np.linalg.norm(d);eps=.001
            P[k]=v+eps*d;plus=obj();P[k]=v-eps*d;minus=obj();P[k]=v
            self.assertLess(abs(float((g[k]*d).sum())-(plus-minus)/(2*eps)),.002,k)
    def test_projection_actual_direction(self):
        d={"a":np.array([-2.,1.],np.float32),"b":np.array([.5],np.float32)}
        ref={"a":np.array([1.,0.],np.float32),"b":np.array([0.],np.float32)}
        out,was=r.project(d,ref,["a","b"])
        self.assertTrue(was);self.assertGreaterEqual(r.dot(out,ref,["a","b"]),-1e-7)
        self.assertEqual(out["a"][1],1.);self.assertEqual(d["a"][0],-2.)
        same,was=r.project(out,ref,["a","b"]);self.assertFalse(was);self.assertTrue(np.array_equal(same["a"],out["a"]))
    def test_fixed_scales_roundtrip(self):
        rng=np.random.default_rng(1)
        P={"m":rng.normal(size=(7,5)).astype(np.float32),"b":np.ones(3,np.float32)}
        for bits in (2,3):
            profile={"m":(bits,8)}
            q=r.fixed_quantizer(P,profile)
            self.assertTrue(np.array_equal(q(P)["m"],r.mixed.quantize(P,profile)["m"]))
            v=r.copy(P);v["m"]*=1.1
            self.assertEqual(q(v)["m"].shape,P["m"].shape)
            self.assertTrue(np.array_equal(q(v)["b"],P["b"]))
    def test_guard(self):
        initial={"nll":3.,"top1":.3,"kl":.1}
        self.assertTrue(r.guard_ok(initial,initial))
        self.assertFalse(r.guard_ok({**initial,"nll":3.02},initial))
        self.assertFalse(r.guard_ok({**initial,"top1":.28},initial))
        self.assertFalse(r.guard_ok({**initial,"kl":.13},initial))
    def test_new_fixture(self):
        self.assertEqual(set(r.FRESH),set(r.old.FIXTURE))
        fresh=sum(r.FRESH.values(),[]);old=sum(r.old.FIXTURE.values(),[])
        self.assertEqual(len(fresh),32);self.assertEqual(len(set(fresh)),32)
        self.assertFalse(set(old)&set(fresh))
if __name__=="__main__":unittest.main(verbosity=2)
