import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import unittest
import numpy as np
import jepa_encoder as j
from . import pmax_lab as p

class Tests(unittest.TestCase):
    def setUp(self):
        self.cfg=(6,8,1,2);self.ids=np.array([[1,2,3,4,5,6],[6,7,8,9,10,11],[2,4,6,8,10,12]])
        self.x=j.init_params(21,*self.cfg[:2],L=1,H=2,seed=8)
        self.y=p.cp(self.x);self.w=p.pred_init(8)
    def test_derivatives(self):
        rng=np.random.default_rng(42)
        for mode in p.MODES:
            def f():return p.gradients(self.x,self.y,self.w,self.ids,self.cfg,20,42,mode)
            _,gx,gy,gw,_=f()
            self.assertEqual(gy is None,mode=="ema")
            cases=[(self.x,gx,"wte"),(self.w,gw,"W")]+([(self.y,gy,"Wv_0")] if gy is not None else [])
            for values,g,k in cases:
                original=values[k].copy();v=rng.normal(size=original.shape).astype(np.float32);v/=np.linalg.norm(v);eps=.001
                values[k]=original+eps*v;plus=f()[0];values[k]=original-eps*v;minus=f()[0];values[k]=original
                self.assertLess(abs(float((g[k]*v).sum())-(plus-minus)/(2*eps)),.004,(mode,k))
    def test_shared_tied_derivative(self):
        def f():return p.gradients(self.x,self.x,self.w,self.ids,self.cfg,20,42,"shared",.15)
        _,gx,gy,_,_=f()
        v=self.x["wte"].copy();u=np.random.default_rng(42).normal(size=v.shape).astype(np.float32);u/=np.linalg.norm(u);eps=.001
        self.x["wte"]=v+eps*u;plus=f()[0];self.x["wte"]=v-eps*u;minus=f()[0];self.x["wte"]=v
        self.assertLess(abs(float(((gx["wte"]+gy["wte"])*u).sum())-(plus-minus)/(2*eps)),.004)
        P,Y,_,_,_=p.fit(self.x,self.x,self.w,np.tile(self.ids,(6,1)),self.cfg,20,42,"shared",2,bits=2,reg=.15)
        self.assertIs(P,Y)
    def test_both_shared_quantized_gradients(self):
        def quant(P):return p.mixed.quantize(P,p.qprofile(P,3))
        q=quant(self.x)
        a,gx,gy,gw,_=p.gradients(self.x,self.x,self.w,self.ids,self.cfg,20,42,"shared",.15,quant=quant,both_quantized=True)
        b,bx,by,bw,_=p.gradients(q,q,self.w,self.ids,self.cfg,20,42,"shared",.15)
        self.assertAlmostEqual(a,b,places=6)
        for g,h in ((gx,bx),(gy,by),(gw,bw)):
            for k in g: self.assertTrue(np.array_equal(g[k],h[k]),k)
        P,Y,_,_,_=p.fit(self.x,self.x,self.w,np.tile(self.ids,(6,1)),self.cfg,20,42,"shared",2,bits=3,reg=.15,both_quantized=True)
        self.assertIs(P,Y)
    def test_math_probe(self):
        from . import pmax_math_probe as mp
        import bpe
        t=bpe.train_bpe(["parite somme produit"],257)
        a=mp.examples(t,32,0,10);b=mp.examples(t,32,10,20)
        self.assertEqual(len(a[2]),200);self.assertEqual(len(b[2]),200)
        self.assertFalse(set(map(tuple,a[0])) & set(map(tuple,b[0])))
        self.assertEqual(list(a[2][:4]),[0,0,1,0])
    def test_regularizer_placement(self):
        for mode in p.MODES:
            _,_,_,_,row=p.gradients(self.x,self.y,self.w,self.ids,self.cfg,20,42,mode)
            self.assertEqual(row["d2_context"]>0,mode!="asymmetric")
            self.assertEqual(row["d2_target"]>0,mode!="ema")
    def test_qat_train_and_evaluation(self):
        x=np.tile(self.ids,(6,1))
        for mode in p.MODES:
            for bits in (2,3):
                P,Y,W,trace,_=p.fit(self.x,self.y,self.w,x,self.cfg,20,42,mode,2,bits=bits)
                self.assertEqual(len(trace),2);self.assertFalse(np.array_equal(P["wte"],self.x["wte"]))
                self.assertFalse(np.array_equal(Y["wte"],self.y["wte"]))
                q=p.mixed.quantize(P,p.qprofile(P,bits))
                self.assertTrue(np.isfinite(p.evaluate(q,Y,W,self.ids,self.cfg,20,42)["mse"]))
    def test_gate_rejects_collapse(self):
        a=p.assessments(self.x,self.y,self.w,self.x,self.ids,self.cfg,20,42)["0"]
        self.assertFalse(p.gate(a,a))
        bad={**a,"fixed":{**a["fixed"],"mse":0.,"context_std":0.}}
        self.assertFalse(p.gate(bad,a))
if __name__=="__main__":unittest.main(verbosity=2)
