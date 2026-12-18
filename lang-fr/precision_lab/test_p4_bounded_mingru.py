import numpy as np
from . import p4_bounded_mingru as lab
def test_gradients_and_causality():
    r=np.random.default_rng(34);p={k:v.astype(np.float64) for k,v in lab.init(42,8,16).items()};x=r.integers(16,size=(2,6));y=r.integers(16,size=(2,6));_,g=lab.grads(p,x,y)
    for k in ("E","Wz","Wc"):
        d=r.normal(size=p[k].shape).astype(np.float32);d/=np.linalg.norm(d);o=p[k].copy();h=.0001
        p[k]=o+h*d;a=lab.grads(p,x,y)[0];p[k]=o-h*d;b=lab.grads(p,x,y)[0];p[k]=o
        num=(a-b)/(2*h);ana=float(np.sum(g[k]*d));print(k,num,ana)
        np.testing.assert_allclose(num,ana,rtol=1e-4,atol=1e-7)
    y=x.copy();y[:,4:]=r.integers(16,size=(2,2))
    np.testing.assert_allclose(lab.forward(p,x)[:,:4],lab.forward(p,y)[:,:4],atol=1e-6)
    _,_,_,_,h=lab.forward(p,x,True);assert np.max(np.abs(h))<=1.
if __name__=="__main__":test_gradients_and_causality();print("PASS")
