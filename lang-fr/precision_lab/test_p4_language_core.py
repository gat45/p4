"""Finite-difference and alias invariants for the language-first experiment."""
import numpy as np
from . import p4_language_core as lab

def test_sharing_and_shapes():
    a=lab.ARMS[1];p=lab.init(a,60);e=lab.expand(p,a)
    assert e["Wq_0"] is e["Wq_1"] is e["Wq_2"]
    assert sum(v.size for v in p.values())==44976
    assert sum(v.size for v in lab.init(lab.ARMS[2],60).values())==82512
    assert lab.payload(p,2)<lab.payload(p,3)<lab.payload(p,4)
    t=lab.ARMS[-1];g=lab.init(t,60);assert np.shares_memory(lab.expand(g,t)["Wo"],g["E"])

def test_gradient_tied():
    rng=np.random.default_rng(998)
    # Test reduced width but full 3 repeats and tied input/output GRU.
    for arm,k in ((("tiny_shared","transformer",8,3,True),"Wq_0"),(("tiny_gru","gru",8,1,True),"E")):
        p=lab.init(arm,7);x=rng.integers(0,512,(2,4));y=rng.integers(0,512,(2,4))
        loss,g=lab.grads(p,arm,x,y)
        d=rng.standard_normal(p[k].shape).astype(np.float32);d/=np.linalg.norm(d)
        orig=p[k].copy();h=.003
        p[k]=orig+h*d;a=lab.grads(p,arm,x,y)[0]
        p[k]=orig-h*d;b=lab.grads(p,arm,x,y)[0]
        num=(a-b)/(2*h);ana=float(np.sum(g[k]*d))
        print(arm[0],num,ana,abs(num-ana))
        np.testing.assert_allclose(num,ana,rtol=.04,atol=.0003)
        p[k]=orig
        assert np.isfinite(loss) and np.isfinite(lab.logits(p,arm,x)).all()
def test_causal_prefix():
    rng=np.random.default_rng(123);x=rng.integers(0,512,(1,8));y=x.copy();y[:,4:]=rng.integers(0,512,(1,4))
    for arm in lab.ARMS:
        p=lab.init(arm,9);np.testing.assert_allclose(lab.logits(p,arm,x)[:,:4],lab.logits(p,arm,y)[:,:4],atol=1e-6,rtol=1e-6)
if __name__=="__main__":
    for f in (test_sharing_and_shapes,test_gradient_tied,test_causal_prefix):f();print(f.__name__,"PASS")
