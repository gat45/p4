"""Small tied-representation benchmark using SIGReg-inspired Epps–Pulley.
Normalized by sample count, 64 sketches, symmetric 17-knot quadrature.
Not an exact LeJEPA reproduction. Training only, no published checkpoints.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,hashlib,json
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf,jepa_encoder as j
from . import pmax_lab as p,pmax_math_probe as mp

def sketch(d,seed,slices=64,dtype=np.float32):
    if not 1<=slices<=1024 or d<1:raise ValueError("invalid sketch shape")
    a=np.random.default_rng(seed).standard_normal((d,slices)).astype(dtype)
    return a/np.maximum(np.linalg.norm(a,axis=0,keepdims=True),np.finfo(dtype).tiny)
def ep(h,a,radius=5.,knots=9):
    """Mean over slices of integrated squared empirical CF error, divided by N.
    Analytic derivative on original latent; positive-half trapezoid doubled.
    """
    h=np.asarray(h);a=np.asarray(a,dtype=h.dtype)
    if h.ndim!=2 or len(h)<2 or a.ndim!=2 or a.shape[0]!=h.shape[1] or not np.isfinite(h).all() or not np.isfinite(a).all() or not 2<=knots<=129 or not 0<radius<=10:
        raise ValueError("invalid SIGReg input")
    t=np.linspace(0,radius,knots,dtype=h.dtype)
    phi=np.exp(-.5*t*t)
    weight=phi*(2*radius/(knots-1));weight[[0,-1]]*=.5
    angles=(h@a)[:,:,None]*t
    c=np.cos(angles);s=np.sin(angles)
    dr=c.mean(axis=0)-phi;di=s.mean(axis=0)
    loss=float(((dr*dr+di*di)*weight).sum()/a.shape[1])
    dproj=(2/(len(h)*a.shape[1]))*((-s*dr+c*di)*(weight*t)).sum(axis=-1)
    return loss,(dproj@a.T).astype(h.dtype,copy=False)
def sig(h,seed,slices=64):
    return ep(h,sketch(h.shape[1],seed+900000,slices,h.dtype))
def diagnostics(h,seed=777):
    a=sketch(h.shape[1],seed,256,h.dtype)
    z=h-h.mean(0);C=z.T@z/max(1,len(z)-1);I=np.eye(h.shape[1])
    return {"ep_heldout":ep(h,a)[0],"mean_rms":float(np.sqrt(np.mean(h.mean(0)**2))),"cov_isotropy_rmse":float(np.sqrt(np.mean((C-I)**2))),"std":float(np.sqrt(np.mean(z**2))),"rank":p.stat(h)["rank"]}
def fresh_data(extension=False):
    train,dev,_,mid,digest=p.data(True)
    stories,_=cf.load_full();tok=bpe.train_bpe(stories[:50],257)
    known={tuple(x) for x in train};known.update(tuple(x) for x in dev)
    rows=[]
    for s in stories[970:1000]:
        tokids=bpe.encode(s,tok)
        rows.extend(tuple(tokids[i:i+32]) for i in range(0,len(tokids)-31,32))
    pool=np.array([v for v in dict.fromkeys(rows) if v not in known])
    audit=pool[np.random.default_rng(20261218).choice(len(pool),64,replace=False)]
    if extension:
        used={tuple(x) for x in audit};pool=np.array([v for v in pool if tuple(v) not in used]);audit=pool[np.random.default_rng(20261219).choice(len(pool),64,replace=False)]
    return train,dev,audit,mid,digest,tok
def evaluate(P,ref,W,X,cfg,mid,bits,seed):
    Q=p.mixed.quantize(P,p.qprofile(P,bits)) if bits else P
    ctx,mask=j.masked_block(X,mid,.3,seed)
    x=j.encode(Q,ctx,*cfg)[mask];y=j.encode(Q,X,*cfg)[mask]
    return {"native":p.evaluate(Q,Q,W,X,cfg,mid,seed),"fixed":p.evaluate(Q,ref,W,X,cfg,mid,seed),"context_distribution":diagnostics(x),"target_distribution":diagnostics(y)}
def gate_detail(a,b):
    f=a["fixed"];fb=b["fixed"];n=a["native"];nb=b["native"]
    ratio={"fixed_mse":f["mse"]/max(fb["mse"],1e-12),"context_std":f["context_std"]/max(fb["context_std"],1e-12),"context_rank":f["context_rank"]/max(fb["context_rank"],1e-12),"target_std":n["target_std"]/max(nb["target_std"],1e-12),"target_rank":n["target_rank"]/max(nb["target_rank"],1e-12)}
    return {"pass":p.gate(a,b),"ratios":ratio,"failed":[k for k,v in ratio.items() if (v>=1 if k=="fixed_mse" else v<.7)]}
def run(args):
    train,dev,audit,mid,digest,tok=fresh_data(args.cycle=="extension");cfg=(32,64,2,4)
    # Probe is not used to select models. New test operand range.
    mt=mp.examples(tok,32,0,10);ma=mp.examples(tok,32,30,40) if args.cycle=="extension" else mp.examples(tok,32,20,30)
    res=dict(split=("train 0:50, dev 900:910, audit 970:1000; exact dedup against train and sampled dev; same corpus, not independent source"+("; second audit windows disjoint from initial audit, stories overlap" if args.cycle=="extension" else "")),cycle=args.cycle,corpus_sha256=digest,seed_list=args.seeds,train_windows=len(train),audit_windows=len(audit),cfg=cfg,steps=args.steps,qat_steps=args.qat_steps,rows=[],baselines={})
    retained=[]
    plans=[("vicreg",.15,None),("sigreg_low",.5,sig),("sigreg_mid",2.,sig),("sigreg_high",8.,sig)]
    if args.cycle=="extension":
        plans=[("vicreg",.15,None),("vicreg_floor60",.15,floor60),("hybrid_light",.15,hybrid_light),("hybrid_scaled",.15,hybrid_scaled)]
    for seed in args.seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
        base={str(b):evaluate(ref,ref,pred,dev,cfg,mid,b,12345) for b in (0,2,3)}
        res["baselines"][str(seed)]={"dev":base}
        for name,lam,reg in plans:
            P,Y,W,trace,seconds=p.fit(ref,ref,pred,train,cfg,mid,seed,"shared",args.steps,reg=lam,regularizer=reg)
            for bits in (0,2,3):
                if bits:
                    q,y,v,qt,ss=p.fit(P,Y,W,train,cfg,mid,seed+10000,"shared",args.qat_steps,lr=.0002,reg=lam,bits=bits,both_quantized=True,regularizer=reg)
                else:q,y,v,qt,ss=P,Y,W,trace,seconds
                a=evaluate(q,ref,v,dev,cfg,mid,bits,12345);g=gate_detail(a,base[str(bits)])
                row=dict(seed=seed,method=name,lambda_branch=lam,bits=bits,dev=a,gate=g,trace=qt,pretrain_trace=trace if bits==0 else None,seconds=ss)
                res["rows"].append(row);retained.append((q,ref,v))
                print(json.dumps({k:v for k,v in row.items() if k not in ("trace","pretrain_trace")},allow_nan=False),flush=True)
        args.out.with_suffix(".progress.json").write_text(json.dumps(res,allow_nan=False)+"\n")
    # Freeze all arm decisions before evaluating the held-out stories/probe.
    for seed in args.seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
        res["baselines"][str(seed)]["audit"]={str(b):evaluate(ref,ref,pred,audit,cfg,mid,b,54321) for b in (0,2,3)}
        res["baselines"][str(seed)]["math"]={str(b):mp.probe(p.mixed.quantize(ref,p.qprofile(ref,b)) if b else ref,mt,ma,cfg) for b in (0,2,3)}
    for row,(q,ref,w) in zip(res["rows"],retained):
        bits=row["bits"]
        row["audit"]=evaluate(q,ref,w,audit,cfg,mid,bits,54321)
        row["math"]=mp.probe(p.mixed.quantize(q,p.qprofile(q,bits)) if bits else q,mt,ma,cfg)
    args.out.write_text(json.dumps(res,indent=2,allow_nan=False)+"\n")
    return res
def floor60(h,seed):
    return j.stability(h,floor=.60,variance_weight=20.)
def hybrid_light(h,seed):
    # Per-branch effective coefficients .15 D2 and .03 unit-Gaussian EP.
    a,g=j.stability(h,variance_weight=20.);b,v=sig(h,seed)
    return a+.2*b,g+.2*v
def hybrid_scaled(h,seed):
    # Fixed target std .65, not a rescaling from observed statistics.
    # Per-branch coefficients .15 D2 and .10 normalized EP.
    a,g=j.stability(h,variance_weight=20.);b,v=sig(h/.65,seed)
    return a+(.10/.15)*b,g+(.10/.15)*v/.65
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,required=True);ap.add_argument("--cycle",choices=["initial","extension"],default="initial");ap.add_argument("--steps",type=int,default=48);ap.add_argument("--qat-steps",type=int,default=16);ap.add_argument("--seeds",type=int,nargs="+",default=[42,43,44,45]);a=ap.parse_args()
    if not 1<=a.steps<=128 or not 1<=a.qat_steps<=64 or not 1<=len(a.seeds)<=6 or len(set(a.seeds))!=len(a.seeds):ap.error("bounded configuration")
    run(a)
