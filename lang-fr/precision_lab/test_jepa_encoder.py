import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import unittest
import numpy as np
import jepa_encoder as j

class Tests(unittest.TestCase):
    def test_mask_dedicated_and_block(self):
        x=np.tile(np.arange(8),(3,1));ctx,m=j.masked_block(x,9,.4,42)
        self.assertTrue(np.all(ctx[m]==9));self.assertTrue(np.array_equal(ctx[~m],x[~m]))
        self.assertFalse(m[:,0].any())
        for row in m:
            ix=np.flatnonzero(row);self.assertEqual(len(ix),3);self.assertTrue(np.all(np.diff(ix)==1))
        with self.assertRaises(ValueError):j.masked_block(x,7,.4,42)
    def test_penalty_gradient(self):
        rng=np.random.default_rng(42);h=rng.normal(size=(8,4))*.2
        loss,g=j.stability(h);d=rng.normal(size=h.shape);d/=np.linalg.norm(d);eps=1e-5
        plus=j.stability(h+eps*d)[0];minus=j.stability(h-eps*d)[0]
        self.assertAlmostEqual((plus-minus)/(2*eps),float((g*d).sum()),places=5)
        self.assertTrue(np.isfinite(loss))
    def test_encoder_and_predictor_gradient(self):
        P=j.init_params(20,5,d=8,L=1,H=2,seed=8);teacher={k:v.copy() for k,v in P.items()}
        predictor={"W":np.eye(8,dtype=np.float32),"b":np.zeros(8,np.float32)}
        x=np.array([[1,2,3,4,5],[6,7,8,9,10]]);cfg=(5,8,1,2)
        loss,g,pg=j.loss_grad(P,teacher,predictor,x,*cfg,19,seed=42,stability_weight=.3)
        rng=np.random.default_rng(17)
        def obj():return j.loss_grad(P,teacher,predictor,x,*cfg,19,seed=42,stability_weight=.3)[0]
        for values,grads,k in [(P,g,"wte"),(P,g,"Wq_0"),(predictor,pg,"W")]:
            v=values[k];d=rng.normal(size=v.shape).astype(np.float32);d/=np.linalg.norm(d);eps=.001
            values[k]=v+eps*d;plus=obj();values[k]=v-eps*d;minus=obj();values[k]=v
            self.assertLess(abs(float((grads[k]*d).sum())-(plus-minus)/(2*eps)),.002,k)
        self.assertTrue(np.array_equal(teacher["wte"],P["wte"]))
    def test_updates_and_rejection(self):
        P=j.init_params(20,5,d=8,L=1,H=2,seed=8)
        x=np.random.default_rng(2).integers(0,19,size=(24,5))
        _,_,_,r=j.train(P,x,x[:8],(5,8,1,2),19,2,3,.001,8,.3)
        self.assertGreater(r["changed_encoder_values"],0);self.assertGreater(r["changed_predictor_values"],0);self.assertGreater(r["changed_ema_values"],0)
        self.assertFalse(j.quality_gate({**r,"changed_encoder_values":0}))
        self.assertFalse(j.quality_gate({**r,"final_fixed_target":{**r["final_fixed_target"],"latent_std":0.}}))
if __name__=="__main__":unittest.main(verbosity=2)
