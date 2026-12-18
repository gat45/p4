import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import unittest
import numpy as np
import bpe
from . import p4_algo_train as a
class Tests(unittest.TestCase):
    def test_c_exact_exhaustive(self):
        self.assertEqual(a.c_tool()["cases"],60000)
    def test_disjoint_data_and_labels(self):
        tok=bpe.train_bpe(["bonjour mais oui"],257)
        tr=a.data(tok,0,4,(0,1));te=a.data(tok,4,8,(2,3))
        self.assertFalse(set(map(tuple,tr["x"]))&set(map(tuple,te["x"])))
        for ds in (tr,te):
            for op,x,y,label in zip(ds["op"],ds["a"],ds["b"],ds["answer"]):self.assertEqual(a.oracle(int(op),int(x),int(y)),label)
    def test_head_gradient(self):
        h=np.random.default_rng(42).normal(size=(6,8)).astype(np.float32);H=a.head_init(8,42);y=np.arange(6)%4;o=np.arange(6)
        _,g,hg,_,_=a.head_loss(h,H,y,o);d=np.random.default_rng(1).normal(size=h.shape);d/=np.linalg.norm(d);e=.001
        fd=(a.head_loss(h+e*d,H,y,o)[0]-a.head_loss(h-e*d,H,y,o)[0])/(2*e)
        self.assertAlmostEqual(fd,float((g*d).sum()),places=5)
        v=H["A"].copy();u=np.random.default_rng(2).normal(size=v.shape).astype(np.float32);u/=np.linalg.norm(u)
        H["A"]=v+e*u;plus=a.head_loss(h,H,y,o)[0];H["A"]=v-e*u;minus=a.head_loss(h,H,y,o)[0]
        self.assertLess(abs((plus-minus)/(2*e)-float((hg["A"]*u).sum())),.0002)
    def test_guard(self):
        n=dict(retrieval=.8,context_std=.8,context_rank=12,target_std=.8,target_rank=12)
        r=dict(native=n,fixed=dict(mse=.4));self.assertTrue(a.guarded(r,r,True)["pass_all"])
        bad=dict(native={**n,"retrieval":.7},fixed=dict(mse=.4));self.assertFalse(a.guarded(bad,r,True)["pass_all"])
        self.assertFalse(a.guarded(r,r,False)["pass_all"])
if __name__=="__main__":unittest.main(verbosity=2)
