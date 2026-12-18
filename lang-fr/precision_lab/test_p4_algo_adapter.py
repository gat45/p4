import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import unittest
import numpy as np
import bpe
from . import p4_algo_adapter as a,p4_algo_train as base

class Tests(unittest.TestCase):
    def test_mlp_gradient(self):
        rng=np.random.default_rng(42)
        x=rng.normal(size=(6,8)).astype(np.float32)
        h=a.init(8,42,True)
        y=np.arange(6)%4; op=np.arange(6)
        _,g=a.gradients(x,h,y,op)
        direction=rng.normal(size=h["H"].shape).astype(np.float32)
        direction/=np.linalg.norm(direction)
        old=h["H"].copy(); e=1e-3
        h["H"]=old+e*direction; plus=a.gradients(x,h,y,op)[0]
        h["H"]=old-e*direction; minus=a.gradients(x,h,y,op)[0]
        self.assertAlmostEqual((plus-minus)/(2*e),float((g["H"]*direction).sum()),delta=3e-4)
    def test_new_audit_disjoint(self):
        tok=bpe.train_bpe(["bonjour mais oui"],257)
        d=base.data(tok,0,4,(0,1)); z=a.data(tok,4,8,1)
        self.assertFalse(set(map(tuple,d["x"]))&set(map(tuple,z["x"])))
        self.assertEqual(len(z["x"]),192)
        for op,x,y,label in zip(z["op"],z["a"],z["b"],z["answer"]):
            self.assertEqual(base.oracle(int(op),int(x),int(y)),label)
    def test_head_only_fit_and_round(self):
        rng=np.random.default_rng(7); x=rng.normal(size=(32,8)).astype(np.float32); before=x.copy()
        d=dict(answer=np.arange(32)%4,op=np.arange(32)%6,a=np.arange(32),b=np.arange(32))
        h,trace=a.fit(x,d,42,4,True)
        self.assertTrue(np.array_equal(x,before))
        self.assertEqual(len(trace),4)
        scores=a.evaluate(x,d,{k:v.astype(np.float16).astype(np.float32) for k,v in h.items()})
        self.assertTrue(all(0<=v<=1 for k,v in scores.items() if k!="rows"))
if __name__=="__main__":unittest.main(verbosity=2)
