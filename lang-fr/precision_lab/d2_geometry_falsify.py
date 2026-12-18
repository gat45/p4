"""Reproduce the two D2 source definitions, test counterexamples, propose diagnostics.
No assertion about a trained LLM or the biological universality of these matrices.
Source revisions are pinned in the accompanying report.
"""
import json
import numpy as np

def historical_alpha(W,cutoff=1e-5):
    S=np.linalg.svd(W,compute_uv=False)
    S=S[S>cutoff]
    return float(max(-2*np.polyfit(np.log(np.arange(1,len(S)+1)),np.log(S),1)[0],1.)) if len(S)>=2 else 2.

def historical_builder(N,sigma_B,seed):
    # Equivalent formulas and same legacy RNG as build_bio_W.py. No global RNG mutation.
    rng=np.random.RandomState(seed)
    W=rng.randn(N,N)*(rng.rand(N,N)<.1)
    norm=np.sqrt(np.linalg.eigvalsh(W@W.T).max())
    return W*(sigma_B/norm) if norm>0 else W

def diagnostic(W,cutoff=1e-8):
    W=np.asarray(W,dtype=np.float64)
    if W.ndim!=2 or not W.size or not np.isfinite(W).all() or not 0<cutoff<1:
        return dict(valid=False,reason="invalid_input")
    S=np.linalg.svd(W,compute_uv=False)
    if not S[0]>0:return dict(valid=False,reason="zero_matrix")
    S=S[S>cutoff*S[0]]
    if len(S)<3:return dict(valid=False,reason="insufficient_singular_values",retained=len(S))
    x=np.log(np.arange(1,len(S)+1));y=np.log(S/S[0]);slope,intercept=np.polyfit(x,y,1)
    rss=float(np.sum((y-slope*x-intercept)**2));tss=float(np.sum((y-y.mean())**2))
    return dict(valid=True,rank_exponent=float(-2*slope),rank_fit_r2=1-rss/tss if tss>0 else None,retained=len(S),cutoff=cutoff,
                spectral_norm=float(S[0]),rho=float(np.max(abs(np.linalg.eigvals(W)))) if W.shape[0]==W.shape[1] else None,
                note="rank slope only, not density exponent or stability certificate")

def run():
    # Identical entire singular spectrum, opposite linear stability.
    A=np.diag([1.04,.2]);B=np.array([[0.,1.04],[.2,0.]])
    xs=[]
    for W in (A,B):
        x=np.array([1e-6,1e-6]);norms=[]
        for _ in range(64):
            x=np.tanh(W@x);norms.append(float(np.linalg.norm(x)))
        xs.append(dict(W=W.tolist(),singular_values=np.linalg.svd(W,compute_uv=False).tolist(),
                       alpha=historical_alpha(W),rho=float(max(abs(np.linalg.eigvals(W)))),initial_norm=float(np.sqrt(2)*1e-6),
                       final_norm=norms[-1],trace=norms))
    # Stable individually, noncontracting under alternating dynamics.
    C=np.array([[0.,1.04],[0.,0.]]);D=C.T
    switching=dict(rho_C=float(max(abs(np.linalg.eigvals(C)))),rho_D=float(max(abs(np.linalg.eigvals(D)))),
                   product_rho=float(max(abs(np.linalg.eigvals(C@D)))),per_step_growth=float(np.sqrt(max(abs(np.linalg.eigvals(C@D))))))
    # Same random sparse matrix, only global rescaling as in source.
    scans=[]
    for seed in range(16):
        for norm in (.5,.8,1.,1.04,1.2,2.):
            W=historical_builder(128,norm,seed)
            scans.append(dict(seed=seed,target=norm,historical_alpha=historical_alpha(W),**diagnostic(W)))
    # An exactly flat nonzero spectrum is not a heavy-tail fit; slope 0 not clamped.
    return dict(orientation=xs,switching=switching,scans=scans,
                flat=diagnostic(np.eye(8)),zero=diagnostic(np.zeros((8,8))),
                rank_one=diagnostic(np.ones((8,8))),scale_small=diagnostic(np.diag(np.geomspace(1,.01,8))*1e-12),
                scale_large=diagnostic(np.diag(np.geomspace(1,.01,8))*1e12),
                historical_small=historical_alpha(np.diag(np.geomspace(1,.01,8))*1e-12),
                historical_flat=historical_alpha(np.eye(8)))
if __name__=="__main__":print(json.dumps(run(),allow_nan=False,separators=(",",":")))
