"""Falsification of universal claims. Host only; no model promotion or execution.
Same initialization, train budget, mask and FP checkpoints for PTQ comparisons.
Frozen prior audit is diagnostic only; no threshold or hyperparameter tuning on it.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,json,hashlib
from pathlib import Path
import numpy as np
import jepa_encoder as j
from . import pmax_lab as p,sigreg_lab as s,p4_algo_train as base,p4_algo_generalize as g,p4_claim_audit as audit

def counterexamples():
    h=np.ones((1,1))
    for _ in range(6):h=np.block([[h,h],[h,-h]])
    # Every class has the exact same 64 nuisance vectors.
    z=np.tile(.7*h[:,1:33],(6,1));labels=np.repeat(np.arange(6),64)
    assert all(np.array_equal(z[labels==k],z[labels==0]) for k in range(6))
    loss,grad=j.stability(z,floor=.6)
    collapse,cgrad=j.stability(np.zeros_like(z),floor=.6)
    d2=dict(loss=loss,gradient_norm=float(np.linalg.norm(grad)),**p.stat(z),
            identical_classes=6,maximum_class_accuracy=1/6,identity_prediction_mse=0.,
            collapsed_loss=collapse,collapsed_gradient_norm=float(np.linalg.norm(cgrad)))
    # PTQ weight MSE improves, but a decision boundary can move in the wrong direction.
    rng=np.random.default_rng(2026121821);w=rng.normal(size=32).astype(np.float32)
    q2=p.mixed.quant_group(w,2,32)[0];q3=p.mixed.quant_group(w,3,32)[0]
    x=rng.uniform(-1,1,(16384,32)).astype(np.float32)
    scores=np.stack([x@v for v in (w,q2,q3)],axis=1)
    ids=np.flatnonzero((scores[:,0]>0)==(scores[:,1]>0))
    ids=ids[((scores[ids,0]>0)!=(scores[ids,2]>0)) & (abs(scores[ids,0])>.1)]
    i=int(ids[0]);e2=float(np.mean((w-q2)**2));e3=float(np.mean((w-q3)**2))
    assert e3<e2
    quant=dict(w=w.tolist(),x=x[i].tolist(),q2=q2.tolist(),q3=q3.tolist(),
               weight_mse2=e2,weight_mse3=e3,logits=scores[i].tolist())
    # Two heads each correct 3/4; each makes a different highly confident error.
    # Balanced labels, margins are relative to the correct class.
    y=np.array([0,1,0,1]);a=np.array([-10,2,2,2]);b=np.array([2,-10,2,2])
    def head(m):
        W=np.zeros((4,2),np.float32);W[np.arange(4),y]=m
        return dict(W=W,b=np.zeros(2,np.float32))
    h1,h2=head(a),head(b);hm=g.average([h1,h2]);X=np.eye(4,dtype=np.float32)
    soup=dict(labels=y.tolist(),parent1_margins=a.tolist(),parent2_margins=b.tolist(),
              accuracies=[float((g.probs(X,H).argmax(1)==y).mean()) for H in (h1,h2,hm)])
    # Scaling the same wrong logits makes confidence arbitrary without changing argmax.
    logits=np.array([[1.,0.,0.,0.,0.,0.]])
    confidence=[]
    for scale in (1,5,10,20):
        q=g.probs(np.ones((1,1)),dict(W=logits*scale,b=np.zeros(6)))
        confidence.append(dict(scale=scale,prediction=int(q.argmax()),confidence=float(q.max()),truth=1))
    return dict(d2=d2,quant=quant,soup=soup,confidence=confidence)

def grad_probe(P,W,train,cfg,mid,seed,regfn):
    args=(P,P,W,train[:16],cfg,mid,seed,"shared")
    _,a,b,_,m=p.gradients(*args,reg=0.)
    _,c,d,_,n=p.gradients(*args,reg=.15,regularizer=regfn)
    v=np.concatenate([(a[k]+b[k]).ravel() for k in a]).astype(np.float64)
    u=np.concatenate([(c[k]+d[k]).ravel() for k in a]).astype(np.float64)-v
    nv,nu=np.linalg.norm(v),np.linalg.norm(u)
    return dict(mse=m["mse"],d2_context=n["d2_context"],d2_target=n["d2_target"],
                mse_gradient=float(nv),weighted_d2_gradient=float(nu),
                ratio=float(nu/max(nv,1e-20)),cosine=float(v@u/max(nv*nu,1e-20)))

def run(out,seeds):
    train,dev,prior,mid,digest,tok=s.fresh_data(True);cfg=(32,64,2,4)
    domains={"dev":dev,**audit.new_windows(tok,mid)}
    rows=audit.build_audit();total={}
    for r in rows:total[r["family"]]=total.get(r["family"],0)+1
    A=audit.encode_rows(rows,tok)
    # Fixed independent-of-model subsample of the prior audit, stratified by family.
    rng=np.random.default_rng(2026121822);ix=np.sort(np.concatenate([rng.choice(np.flatnonzero(A["family"]==k),min(96,int((A["family"]==k).sum())),replace=False) for k in total]))
    A={k:([v[i] for i in ix] if isinstance(v,list) else v[ix]) for k,v in A.items()}
    total={k:int((A["family"]==k).sum()) for k in total}
    V=g.make_data(tok,0,16,range(8),102,96);D=g.make_data(tok,16,24,(8,9),103,64)
    assert not set(A["text"]) & (set(V["text"])|set(D["text"]))
    L=[g.lex(q["text"]) for q in (V,D,A)]
    res=dict(counterexamples=counterexamples(),corpus_sha256=digest,seed_list=seeds,cfg=cfg,steps=48,
             route_train=len(V["op"]),route_dev=len(D["op"]),diagnostic_totals=total,
             diagnostic_fixture_sha256=hashlib.sha256(json.dumps(A["text"],ensure_ascii=False).encode()).hexdigest(),
             rows=[],route=[],notes="Prior audit reused as diagnostic; all seed/arm decisions fixed. PTQ, not QAT; no device run.")
    def save():Path(out).write_text(json.dumps(res,allow_nan=False,separators=(",",":"))+"\n")
    def route(seed,name,features):
        H=g.pack(g.fit(features[0],V["op"],seed,0,256,.04)[0]);t=g.calibrate(features[1],D,H)
        metrics=audit.classify(features[2],A,H,t,total)
        # Risk/coverage: no threshold selected on the audit.
        curve={str(q):audit.classify(features[2],A,H,q,total) for q in (.5,.7,.9,.95,.99)}
        row=dict(seed=seed,method=name,threshold=t,dev=g.score(features[1],D,H,t),metrics=metrics,threshold_diagnostics=curve)
        res["route"].append(row)
        print("route",seed,name,t,{k:(v["correct"],v["eligible"],v["incorrect_accepted"]) for k,v in metrics.items() if k in ("new_known","new_paraphrase","distractor")},flush=True)
    save()
    for seed in seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
        route(seed,"lexical",L)
        for method,lam,regfn in (("untrained",0.,None),("no_d2",0.,None),("floor50",.15,None),("floor60",.15,s.floor60)):
            if method=="untrained":P,W,trace=ref,pred,[]
            else:P,_,W,trace,_=p.fit(ref,ref,pred,train,cfg,mid,seed,"shared",48,reg=lam,regularizer=regfn)
            probes={"initial":grad_probe(ref,pred,train,cfg,mid,seed,regfn),"final":grad_probe(P,W,train,cfg,mid,seed,regfn)}
            for bits in (2,3):
                Q=p.mixed.quantize(P,p.qprofile(P,bits))
                err=sum(float(np.sum((P[k]-Q[k])**2)) for k in p.matrices(P))/sum(float(np.sum(P[k]**2)) for k in p.matrices(P))
                vals={}
                for name,X in domains.items():
                    m=base.retention(P,ref,W,X,cfg,mid,bits,12345)
                    b=base.retention(ref,ref,pred,X,cfg,mid,bits,12345)
                    vals[name]=dict(metrics=m,baseline=b,gate=s.gate_detail(m,b))
                row=dict(seed=seed,method=method,bits=bits,relative_weight_mse=err,results=vals,probes=probes,trace=trace if bits==3 else [])
                res["rows"].append(row)
                print("encoder",seed,method,bits,{k:(v["gate"]["pass"],v["metrics"]["native"]["retrieval"]) for k,v in vals.items()},flush=True)
                # Same architecture/dimension for random vs trained feature controls.
                features=[np.concatenate((g.inputs(Q,Z,cfg,False),l),axis=1) for Z,l in zip((V,D,A),L)]
                route(seed,method+"_ptq"+str(bits),features)
                save()
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--seeds",type=int,nargs="+",default=[50,51,52]);v=a.parse_args()
    if not 1<=len(v.seeds)<=5 or len(set(v.seeds))!=len(v.seeds):a.error("bounded")
    run(v.out,v.seeds)
