"""Host ablation: EMA versus trainable asymmetric/symmetric D2 targets.
PMAX-inspired adaptation, not a replication of the 1992 system.
No deployment or checkpoint publication. QAT uses an STE on encoder matrices.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,hashlib,json,math,time
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf,jepa_encoder as j,transformer as tr
from . import mixed

MODES=("ema","asymmetric","symmetric")
ALL_MODES=MODES+("shared",)
def cp(p): return {k:v.copy() for k,v in p.items()}
def matrices(p): return {k for k,v in p.items() if v.ndim==2}
def qprofile(p,bits): return {k:(bits,32) for k in matrices(p)}
def stat(h):
    z=h-h.mean(0)
    s=np.linalg.svd(z,compute_uv=False)**2
    return dict(std=float(np.sqrt(np.mean(z**2))),rank=float(s.sum()**2/max(np.sum(s*s),1e-20)))
def pred_init(d):return {"W":np.eye(d,dtype=np.float32),"b":np.zeros(d,np.float32)}

def gradients(P,Y,W,ids,cfg,mask_id,seed,mode,reg=.3,var=20.,quant=None,both_quantized=False,regularizer=None):
    if mode not in ALL_MODES:raise ValueError("invalid mode")
    T,d,L,H=cfg;ctx,mask=j.masked_block(ids,mask_id,.3,seed)
    S=quant(P) if quant else P
    if both_quantized and mode!="shared":raise ValueError("both_quantized is tied-only")
    U=S if both_quantized else Y
    x=j.encode(S,ctx,*cfg)[mask];y=j.encode(U,ids,*cfg)[mask]
    res=x@W["W"]+W["b"]-y
    delta=2*res/res.size
    mse=float(np.mean(res**2))
    dx=delta@W["W"].T;dy=-delta
    pg={"W":x.T@delta,"b":delta.sum(0)}
    rx=ry=0.
    reg_fn=(lambda h:j.stability(h,variance_weight=var)) if regularizer is None else (lambda h:regularizer(h,seed))
    # Same variance/covariance penalty; placement is the isolated factor.
    if mode in ("ema","symmetric","shared") and reg:
        rx,g=reg_fn(x);dx+=reg*g
    if mode in ("asymmetric","symmetric","shared") and reg:
        ry,g=reg_fn(y);dy+=reg*g
    def backward(p,seq,dh):
        def obj(h):
            out=np.zeros_like(h);out[mask]=dh
            return 0.,out
        return tr.loss_and_grad(p,seq,np.zeros_like(seq),T,d,L,H,4*d,language_weight=0.,hidden_objective=obj)[1]
    gx=backward(S,ctx,dx)
    gy=backward(U,ids,dy) if mode!="ema" else None
    return mse+reg*(rx+ry),gx,gy,pg,dict(mse=mse,d2_context=float(rx),d2_target=float(ry))

def fit(P,Y,W,train,cfg,mask_id,seed,mode,steps,lr=.001,reg=.3,var=20.,bits=0,both_quantized=False,regularizer=None):
    P,Y,W=cp(P),cp(Y),cp(W)
    if mode=="shared":Y=P
    profile=qprofile(P,bits) if bits else None
    q=(lambda p:mixed.quantize(p,profile)) if bits else None
    groups=[(P,None),(W,None)]+([(Y,None)] if mode in ("asymmetric","symmetric") else [])
    states=[({k:np.zeros_like(v) for k,v in p.items() if k!="ema_decay"},{k:np.zeros_like(v) for k,v in p.items() if k!="ema_decay"}) for p,_ in groups]
    rng=np.random.default_rng(seed);trace=[];start=time.monotonic()
    order=rng.permutation(len(train));pos=0
    for step in range(1,steps+1):
        if pos+16>len(order):order=rng.permutation(len(train));pos=0
        ids=train[order[pos:pos+16]];pos+=16
        loss,gx,gy,pg,row=gradients(P,Y,W,ids,cfg,mask_id,seed+step-1,mode,reg,var,q,both_quantized,regularizer)
        if mode=="shared":
            gx={k:gx[k]+gy[k] for k in gx};gy=None
        gs=[gx,pg]+([gy] if gy is not None else [])
        allg=[g[k] for g,(m,_) in zip(gs,states) for k in m]
        if not np.isfinite(loss) or any(not np.isfinite(g).all() for g in allg):raise ValueError("nonfinite")
        norm=math.sqrt(sum(float(np.sum(g*g)) for g in allg));clip=min(1.,1./max(norm,1e-12))
        for (p,_),g,(m,v) in zip(groups,gs,states):
            for k in m:
                gg=clip*g[k];m[k]=.9*m[k]+.1*gg;v[k]=.999*v[k]+.001*gg**2
                p[k]-=lr*(m[k]/(1-.9**step))/(np.sqrt(v[k]/(1-.999**step))+1e-8)
        if mode=="ema":
            decay=float(P["ema_decay"])
            for k in Y:
                if k!="ema_decay":Y[k]=decay*Y[k]+(1-decay)*P[k]
        trace.append(dict(step=step,loss=loss,grad_norm=norm,**row))
    return P,Y,W,trace,time.monotonic()-start

def evaluate(P,Y,W,ids,cfg,mask_id,seed):
    """Match the corresponding window against other windows at identical position.
    This is retrieval of context identity, not proof of semantic understanding.
    """
    ctx,mask=j.masked_block(ids,mask_id,.3,seed)
    h=j.encode(P,ctx,*cfg);y=j.encode(Y,ids,*cfg)
    x=h[mask];t=y[mask];pred=x@W["W"]+W["b"]
    # last masked position per query, same-position distractors
    pos=np.where(mask,np.arange(ids.shape[1]),-1).max(1)
    query=h[np.arange(len(ids)),pos]@W["W"]+W["b"]
    scores=[]
    for i,p in enumerate(pos):
        cand=y[:,p];q=query[i]
        sim=(cand@q)/np.maximum(np.linalg.norm(cand,axis=1)*np.linalg.norm(q),1e-8)
        # Exclude exact identical causal prefixes, which are indistinguishable.
        same=np.all(ids[:,:p+1]==ids[i,:p+1],axis=1);same[i]=False
        sim[same]=-np.inf
        scores.append((float(sim[i]),float(np.max(np.delete(sim,i))),int(np.argmax(sim)==i)))
    a=np.array(scores)
    xs=stat(x);ys=stat(t)
    return dict(mse=float(np.mean((pred-t)**2)),context_std=xs["std"],context_rank=xs["rank"],target_std=ys["std"],target_rank=ys["rank"],retrieval=float(a[:,2].mean()),margin=float((a[:,0]-a[:,1]).mean()),queries=len(ids))

def assessments(P,Y,W,reference,ids,cfg,mask_id,seed):
    out={}
    for bits in (0,2,3):
        Q=mixed.quantize(P,qprofile(P,bits)) if bits else P
        out[str(bits)]={"fixed":evaluate(Q,reference,W,ids,cfg,mask_id,seed),"native":evaluate(Q,Y,W,ids,cfg,mask_id,seed)}
    return out

def gate(metrics,base):
    # All gates relative to same precision and frozen reference. A rank/variance
    # floor rejects collapsed solutions; retrieval is not optimized by this gate.
    a=metrics["fixed"];b=base["fixed"];n=metrics["native"];nb=base["native"]
    return bool(a["mse"]<b["mse"] and a["context_std"]>=.7*b["context_std"] and a["context_rank"]>=.7*b["context_rank"] and n["target_std"]>=.7*nb["target_std"] and n["target_rank"]>=.7*nb["target_rank"])

def data(extension=False):
    stories,digest=cf.load_full();tok=bpe.train_bpe(stories[:50],257);T=32
    def windows(ss):
        rows=[]
        for s in ss:
            v=bpe.encode(s,tok)
            rows.extend(tuple(v[i:i+T]) for i in range(0,len(v)-T+1,T))
        return np.array(list(dict.fromkeys(rows)),np.int64)
    train=windows(stories[:50]);dev=windows(stories[900:910]);audit=windows(stories[930:950] if extension else stories[910:930])
    known={tuple(x) for x in train}
    dev=np.array([x for x in dev if tuple(x) not in known])
    known.update(tuple(x) for x in dev)
    audit=np.array([x for x in audit if tuple(x) not in known])
    def sample(x,seed):return x[np.random.default_rng(seed).choice(len(x),64,replace=False)]
    dev,audit=sample(dev,42),sample(audit,20261218)
    return train,dev,audit,tok["vocab_size"],digest

def run(args):
    train,dev,audit,mid,digest=data(args.cycle=="extension");cfg=(32,64,2,4);args.out.mkdir(parents=True,exist_ok=True)
    result=dict(corpus_sha256=digest,train_windows=len(train),dev_windows=len(dev),audit_windows=len(audit),split=("train stories 0:50, dev 900:910, audit "+("930:950" if args.cycle=="extension" else "910:930")+"; dedup exact windows; audit not external"),cycle=args.cycle,cfg=cfg,steps=args.steps,qat_steps=args.qat_steps,arms=[],bases={})
    # Audit is evaluated only after all development decisions.
    retained=[]
    def record(seed,mode,stage,bits,P,Y,W,base,ref,trace,seconds,reg):
        a=assessments(P,Y,W,ref,dev,cfg,mid,12345)
        row=dict(seed=seed,mode=mode,reg=reg,stage=stage,train_bits=bits,dev=a,gate={k:gate(v,base[k]) for k,v in a.items()},seconds=seconds,trace=trace,changed_context=sum(int(np.count_nonzero(P[k]!=ref[k])) for k in P if k!="ema_decay"),changed_target=sum(int(np.count_nonzero(Y[k]!=ref[k])) for k in Y if k!="ema_decay"))
        result["arms"].append(row);retained.append((P,Y,W,ref))
        print(json.dumps({k:v for k,v in row.items() if k!="trace"},separators=(",",":")),flush=True)
        return row
    baseret=[]
    for seed in args.seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=pred_init(cfg[1])
        base=assessments(ref,ref,pred,ref,dev,cfg,mid,12345)
        result["bases"][str(seed)]={"dev":base};baseret.append((seed,ref,pred))
        for mode,reg in ((("ema",.3),("symmetric",.15),("shared",.15)) if args.cycle=="extension" else tuple((m,.3) for m in MODES)):
            P,Y,W,trace,secs=fit(ref,ref,pred,train,cfg,mid,seed,mode,args.steps,reg=reg)
            record(seed,mode,"fp_train",0,P,Y,W,base,ref,trace,secs,reg)
            # Controlled continuation from same parent, same data/order, step budget and LR.
            for bits in (0,2,3):
                pp,yy,ww,tt,ss=fit(P,Y,W,train,cfg,mid,seed+10000,mode,args.qat_steps,lr=.0002,reg=reg,bits=bits)
                record(seed,mode,"continuation",bits,pp,yy,ww,base,ref,tt,ss,reg)
        (args.out/"progress.json").write_text(json.dumps(result,allow_nan=False)+"\n")
    for seed,ref,pred in baseret:
        result["bases"][str(seed)]["audit"]=assessments(ref,ref,pred,ref,audit,cfg,mid,54321)
    for row,(P,Y,W,ref) in zip(result["arms"],retained):
        row["audit"]=assessments(P,Y,W,ref,audit,cfg,mid,54321)
    # Model storage estimate, context only, FP16 vectors; no header alignment.
    result["storage_bytes"]={str(b):mixed.payload(ref,qprofile(ref,b),sum(2*v.size for k,v in ref.items() if k not in matrices(ref) and k!="ema_decay")) for b in (2,3)}
    result["fp16_bytes"]=sum(2*v.size for k,v in ref.items() if k!="ema_decay")
    (args.out/"results.json").write_text(json.dumps(result,allow_nan=False,indent=2)+"\n")
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--cycle",choices=["initial","extension"],default="initial");p.add_argument("--steps",type=int,default=48);p.add_argument("--qat-steps",type=int,default=16);p.add_argument("--seeds",type=int,nargs="+",default=[42,43,44]);a=p.parse_args()
    if not 1<=a.steps<=128 or not 1<=a.qat_steps<=64 or not 1<=len(a.seeds)<=5 or len(set(a.seeds))!=len(a.seeds):p.error("bounded steps and unique seeds")
    run(a)
