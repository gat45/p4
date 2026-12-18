import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import unittest
import numpy as np
import jepa_encoder as j
from . import sigreg_lab as s,pmax_lab as p

class Tests(unittest.TestCase):
    def test_derivative_fp64(self):
        rng=np.random.default_rng(42);h=rng.normal(size=(11,6));a=s.sketch(6,123,13,np.float64);u=rng.normal(size=h.shape);u/=np.linalg.norm(u)
        loss,g=s.ep(h,a);eps=1e-5
        fd=(s.ep(h+eps*u,a)[0]-s.ep(h-eps*u,a)[0])/(2*eps)
        self.assertAlmostEqual(fd,float((g*u).sum()),places=8)
        self.assertTrue(np.isfinite(loss))
    def test_distribution_and_rotated_directions(self):
        rng=np.random.default_rng(42);h=rng.normal(size=(1024,8));a=s.sketch(8,3,32,np.float64)
        loss,_=s.ep(h,a);zero,_=s.ep(np.zeros_like(h),a);shift,_=s.ep(h+2,a);shrink,_=s.ep(.2*h,a)
        self.assertLess(loss,min(zero,shift,shrink))
        self.assertTrue(np.allclose(np.linalg.norm(a,axis=0),1.))
        O=np.linalg.qr(rng.normal(size=(8,8)))[0]
        self.assertAlmostEqual(loss,s.ep(h@O,O.T@a)[0],places=10)
        self.assertTrue(np.array_equal(a,s.sketch(8,3,32,np.float64)))
    def test_quadrature_against_full_symmetric_grid(self):
        h=np.random.default_rng(123).normal(size=(9,5));a=s.sketch(5,88,7,np.float64)
        t=np.linspace(-5,5,17);f=np.exp(-t*t/2);phase=(h@a)[:,:,None]*t
        cf=np.exp(1j*phase).mean(0)
        expected=(np.trapezoid if hasattr(np,"trapezoid") else np.trapz)(abs(cf-f)**2*f,t,axis=-1).mean()
        self.assertAlmostEqual(s.ep(h,a)[0],expected,places=12)
    def test_tied_gradient_and_update(self):
        cfg=(6,8,1,2);P=j.init_params(21,*cfg[:2],L=1,H=2,seed=8);W=p.pred_init(8);ids=np.array([[1,2,3,4,5,6],[6,7,8,9,10,11],[2,4,6,8,10,12]])
        def f():return p.gradients(P,P,W,ids,cfg,20,42,"shared",2.,regularizer=s.sig)
        _,gx,gy,_,_=f()
        v=P["wte"].copy();u=np.random.default_rng(42).normal(size=v.shape).astype(np.float32);u/=np.linalg.norm(u);eps=.001
        P["wte"]=v+eps*u;plus=f()[0];P["wte"]=v-eps*u;minus=f()[0];P["wte"]=v
        self.assertLess(abs(float(((gx["wte"]+gy["wte"])*u).sum())-(plus-minus)/(2*eps)),.004)
        for bits in (2,3):
            q,y,_,trace,_=p.fit(P,P,W,np.tile(ids,(6,1)),cfg,20,42,"shared",2,bits=bits,reg=2.,both_quantized=True,regularizer=s.sig)
            self.assertIs(q,y);self.assertEqual(len(trace),2);self.assertFalse(np.array_equal(P["wte"],q["wte"]))
    def test_hybrid_gradients(self):
        h=np.random.default_rng(42).normal(size=(13,8))*.4
        d=np.random.default_rng(23).normal(size=h.shape);d/=np.linalg.norm(d);eps=1e-5
        for f in (s.floor60,s.hybrid_light,s.hybrid_scaled):
            l,g=f(h,42);fd=(f(h+eps*d,42)[0]-f(h-eps*d,42)[0])/(2*eps)
            self.assertAlmostEqual(fd,float((g*d).sum()),places=7)
    def test_rejects_bad_inputs(self):
        with self.assertRaises(ValueError):s.ep(np.ones((1,5)),np.ones((5,6)))
        h=np.ones((4,5));h[0,0]=np.nan
        with self.assertRaises(ValueError):s.ep(h,np.ones((5,6)))
    def test_legacy_regularizer_unchanged(self):
        cfg=(6,8,1,2);P=j.init_params(21,*cfg[:2],L=1,H=2,seed=8);W=p.pred_init(8);ids=np.array([[1,2,3,4,5,6],[6,7,8,9,10,11],[2,4,6,8,10,12]])
        a=p.gradients(P,P,W,ids,cfg,20,42,"shared",.15)
        b=p.gradients(P,P,W,ids,cfg,20,42,"shared",.15,regularizer=lambda h,_:j.stability(h,variance_weight=20.))
        self.assertEqual(a[0],b[0])
        for x,y in zip(a[1:4],b[1:4]):
            for k in x:self.assertTrue(np.array_equal(x[k],y[k]))
if __name__=="__main__":unittest.main(verbosity=2)
