"""Encodeur JEPA compact pour le francais (T-JEPA style).

Predire des significations dans l'espace latent, pas des tokens.
Inspire de Pioupiou JEPA, Pantagruel, T-JEPA.

Usage : python jepa_encoder.py --epochs 2 --out artifacts/jepa_encoder.npz
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import numpy as np

import bpe
import transformer as tr
import corpus_full as cf


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


def layernorm(x, g, b, eps=1e-5):
    mean = x.mean(axis=-1, keepdims=True)
    var = ((x - mean) ** 2).mean(axis=-1, keepdims=True)
    inv = 1.0 / np.sqrt(var + eps)
    xhat = (x - mean) * inv
    return xhat * g + b, xhat, inv


def init_params(V, T, d=64, L=2, H=4, seed=0, ema_decay=0.996):
    rng = np.random.default_rng(seed)
    sc = 1.0 / math.sqrt(d)
    P = {
        "wte": rng.normal(0, 0.08, (V, d)).astype(np.float32),
        "wpe": rng.normal(0, 0.08, (T, d)).astype(np.float32),
        "ema_decay": np.array(ema_decay, dtype=np.float32),
    }
    for l in range(L):
        P[f"ln1g_{l}"] = np.ones(d, np.float32)
        P[f"ln1b_{l}"] = np.zeros(d, np.float32)
        P[f"Wq_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        P[f"Wk_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        P[f"Wv_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        P[f"Wo_{l}"] = rng.normal(0, sc, (d, d)).astype(np.float32)
        P[f"ln2g_{l}"] = np.ones(d, np.float32)
        P[f"ln2b_{l}"] = np.zeros(d, np.float32)
        P[f"W1_{l}"] = rng.normal(0, sc, (d, 4 * d)).astype(np.float32)
        P[f"b1_{l}"] = np.zeros(4 * d, np.float32)
        P[f"W2_{l}"] = rng.normal(0, sc, (4 * d, d)).astype(np.float32)
        P[f"b2_{l}"] = np.zeros(d, np.float32)
    P["lnfg"] = np.ones(d, np.float32)
    P["lnfb"] = np.zeros(d, np.float32)
    return P


def encode(P, ids, T, d, L, H):
    """Encode tokens to latent (B, T, d)."""
    B, Tn = ids.shape
    hd = d // H
    x = P["wte"][ids] + P["wpe"][np.arange(Tn)]
    for l in range(L):
        xhat1, _, _ = layernorm(x, P[f"ln1g_{l}"], P[f"ln1b_{l}"])
        Q = xhat1 @ P[f"Wq_{l}"]
        K = xhat1 @ P[f"Wk_{l}"]
        Vv = xhat1 @ P[f"Wv_{l}"]
        Qh = Q.reshape(B, Tn, H, hd).transpose(0, 2, 1, 3)
        Kh = K.reshape(B, Tn, H, hd).transpose(0, 2, 1, 3)
        Vh = Vv.reshape(B, Tn, H, hd).transpose(0, 2, 1, 3)
        scores = (Qh @ Kh.transpose(0, 1, 3, 2)) / math.sqrt(hd)
        mask = np.triu(np.ones((Tn, Tn), dtype=bool), k=1)
        scores = np.where(mask[None, None, :, :], -1e9, scores)
        mx = scores.max(axis=-1, keepdims=True)
        ex = np.exp(scores - mx)
        probs = ex / ex.sum(axis=-1, keepdims=True)
        attnh = probs @ Vh
        attn = attnh.transpose(0, 2, 1, 3).reshape(B, Tn, d)
        attn_out = attn @ P[f"Wo_{l}"]
        x1 = x + attn_out
        xhat2, _, _ = layernorm(x1, P[f"ln2g_{l}"], P[f"ln2b_{l}"])
        a = xhat2 @ P[f"W1_{l}"] + P[f"b1_{l}"]
        r = np.where(a > 0, a, 0.0).astype(np.float32)
        y = r @ P[f"W2_{l}"] + P[f"b2_{l}"]
        x = x1 + y
    xf, _, _ = layernorm(x, P["lnfg"], P["lnfb"])
    return xf


def masked_block(ids, mask_id, ratio=.3, seed=0):
    """Dedicated training-only mask token, contiguous block, keep first token visible."""
    if ids.ndim != 2 or ids.shape[1] < 2 or not 0 < ratio < 1:
        raise ValueError("invalid mask shape or ratio")
    if np.any(ids < 0) or np.any(ids >= mask_id):
        raise ValueError("unmasked input must use tokenizer ids only")
    rng = np.random.default_rng(seed)
    B,T = ids.shape
    width=max(1,min(T-1,round(T*ratio)))
    starts=rng.integers(1,T-width+1,size=B)
    mask=(np.arange(T)[None,:]>=starts[:,None]) & (np.arange(T)[None,:]<starts[:,None]+width)
    ctx=ids.copy();ctx[mask]=mask_id
    return ctx,mask


def stability(h, floor=.5,variance_weight=20.):
    """Variance/covariance penalty inspired by VICReg, not a full reproduction."""
    if h.ndim!=2 or len(h)<2 or not np.isfinite(h).all():raise ValueError("invalid latent batch")
    z=h-h.mean(0);C=z.T@z/(len(z)-1);d=h.shape[1]
    sigma=np.sqrt(np.diag(C)+1e-4)
    gap=np.maximum(0.,floor-sigma)
    off=C-np.diag(np.diag(C))
    loss=float(variance_weight*np.mean(gap**2)+np.sum(off**2)/d)
    dC=2*off/d
    dC[np.diag_indices(d)]=-variance_weight*gap/(d*sigma)
    grad=2*z@dC/(len(z)-1)
    return loss,grad


def loss_grad(P,teacher,predictor,ids,T,d,L,H,mask_id,seed=0,mask_ratio=.3,stability_weight=0.,variance_weight=20.):
    """EMA targets are independent and detached, predictor and context train."""
    ctx,mask=masked_block(ids,mask_id,mask_ratio,seed)
    target=encode(teacher,ids,T,d,L,H)[mask]
    W,b=predictor["W"],predictor["b"]
    pred_grads={}
    def objective(h):
        active=h[mask]
        residual=active@W+b-target
        loss=float(np.mean(residual**2))
        delta=(2./residual.size)*residual
        pred_grads["W"]=active.T@delta
        pred_grads["b"]=delta.sum(0)
        dh=np.zeros_like(h);dh[mask]=delta@W.T
        if stability_weight:
            reg,grad=stability(active,variance_weight=variance_weight)
            loss+=stability_weight*reg;dh[mask]+=stability_weight*grad
        return loss,dh
    loss,g=tr.loss_and_grad(P,ctx,np.zeros_like(ctx),T,d,L,H,4*d,language_weight=0.,hidden_objective=objective)
    return loss,g,pred_grads


def jepa_loss(P,ids,mask_ratio=.3,T=32,d=64,L=2,H=4,seed=0,*,teacher=None,predictor=None,mask_id=None):
    """Measured latent MSE; for learning use loss_grad and optimizer."""
    if mask_id is None:mask_id=P["wte"].shape[0]-1
    if teacher is None:teacher=P
    if predictor is None:predictor={"W":np.eye(d,dtype=np.float32),"b":np.zeros(d,np.float32)}
    ctx,mask=masked_block(ids,mask_id,mask_ratio,seed)
    return float(np.mean((encode(P,ctx,T,d,L,H)[mask]@predictor["W"]+predictor["b"]-encode(teacher,ids,T,d,L,H)[mask])**2))


def evaluate(P,teacher,predictor,ids,cfg,mask_id,seed):
    T,d,L,H=cfg;ctx,mask=masked_block(ids,mask_id,.3,seed)
    h=encode(P,ctx,T,d,L,H)[mask];target=encode(teacher,ids,T,d,L,H)[mask]
    pred=h@predictor["W"]+predictor["b"]
    centered=h-h.mean(0);s=np.linalg.svd(centered,compute_uv=False)**2
    return {"mse":float(np.mean((pred-target)**2)),"latent_std":float(np.sqrt(np.mean(centered**2))),"effective_rank":float(s.sum()**2/max(np.sum(s*s),1e-20)),"masked_tokens":int(mask.sum())}


def train(P,train_ids,validation,cfg,mask_id,epochs,max_steps,lr,seed,stability_weight=0.,variance_weight=20.):
    T,d,L,H=cfg
    teacher={k:v.copy() for k,v in P.items()}
    frozen={k:v.copy() for k,v in P.items()}
    predictor={"W":np.eye(d,dtype=np.float32),"b":np.zeros(d,np.float32)}
    keys=list(k for k in P if k!="ema_decay")
    mom={k:np.zeros_like(P[k]) for k in keys};var={k:np.zeros_like(P[k]) for k in keys}
    pm={k:np.zeros_like(v) for k,v in predictor.items()};pv={k:np.zeros_like(v) for k,v in predictor.items()}
    before=evaluate(P,frozen,predictor,validation,cfg,mask_id,seed+100000)
    n=0;trace=[]
    for epoch in range(epochs):
        rng=np.random.default_rng(seed+epoch);order=rng.permutation(len(train_ids))
        for start in range(0,len(order),16):
            xb=train_ids[order[start:start+16]]
            loss,g,pg=loss_grad(P,teacher,predictor,xb,T,d,L,H,mask_id,seed+n,stability_weight=stability_weight,variance_weight=variance_weight)
            if not np.isfinite(loss) or any(not np.isfinite(z).all() for z in [*g.values(),*pg.values()]):raise ValueError("nonfinite JEPA update")
            n+=1;norm=math.sqrt(sum(float(np.sum(g[k]**2)) for k in keys)+sum(float(np.sum(z*z)) for z in pg.values()))
            clip=min(1.,1./max(1e-12,norm))
            for values,grads,m,v in ((P,g,mom,var),(predictor,pg,pm,pv)):
                for k in m:
                    grad=clip*grads[k];m[k]=.9*m[k]+.1*grad;v[k]=.999*v[k]+.001*grad**2
                    values[k]-=lr*(m[k]/(1-.9**n))/(np.sqrt(v[k]/(1-.999**n))+1e-8)
            decay=float(P["ema_decay"])
            for k in keys:teacher[k]=decay*teacher[k]+(1-decay)*P[k]
            trace.append(float(loss))
            if n>=max_steps:break
        print(f"epoch {epoch+1}/{epochs} steps={n} last_loss={trace[-1]:.6f}",flush=True)
        if n>=max_steps:break
    after=evaluate(P,frozen,predictor,validation,cfg,mask_id,seed+100000)
    ema_eval=evaluate(P,teacher,predictor,validation,cfg,mask_id,seed+100000)
    changes=sum(int(np.count_nonzero(P[k]!=frozen[k])) for k in keys)
    total=sum(P[k].size for k in keys)
    report={"steps":n,"stability_weight":stability_weight,"variance_weight":variance_weight,"initial_fixed_target":before,"final_fixed_target":after,"final_ema_target":ema_eval,"changed_encoder_values":changes,"encoder_values":total,"changed_predictor_values":int(np.count_nonzero(predictor["W"]!=np.eye(d,dtype=np.float32))+np.count_nonzero(predictor["b"])),"changed_ema_values":sum(int(np.count_nonzero(teacher[k]!=frozen[k])) for k in keys),"trace":trace}
    return P,teacher,predictor,report


def quality_gate(report):
    """Fixed-target validation and minimum variance/rank retention; local heuristic."""
    before=report["initial_fixed_target"];after=report["final_fixed_target"]
    vals=[before["mse"],after["mse"],before["latent_std"],after["latent_std"],before["effective_rank"],after["effective_rank"]]
    return bool(all(np.isfinite(vals)) and report["changed_encoder_values"]>0 and after["mse"]<before["mse"] and after["latent_std"]>=.7*before["latent_std"] and after["effective_rank"]>=.7*before["effective_rank"])


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--epochs",type=int,default=2)
    ap.add_argument("--vocab",type=int,default=257)
    ap.add_argument("--T",type=int,default=32)
    ap.add_argument("--d",type=int,default=64)
    ap.add_argument("--layers",type=int,default=2)
    ap.add_argument("--heads",type=int,default=4)
    ap.add_argument("--seed",type=int,default=0)
    ap.add_argument("--max-steps",type=int,default=256)
    ap.add_argument("--lr",type=float,default=.001)
    ap.add_argument("--stability-weight",type=float,default=.3)
    ap.add_argument("--variance-weight",type=float,default=20.)
    ap.add_argument("--out",type=Path,default=Path("artifacts/jepa_encoder.npz"))
    ap.add_argument("--quick",action="store_true")
    args=ap.parse_args()
    if not (257<=args.vocab<=8192 and 2<=args.T<=256 and 1<=args.heads<=args.d<=256 and args.d%args.heads==0 and 1<=args.layers<=8 and 1<=args.max_steps<=2048 and 1<=args.epochs<=20 and 0<args.lr<=.01 and 0<=args.stability_weight<=1 and 0<args.variance_weight<=30):
        ap.error("invalid/beyond-bounded training configuration")
    stories,digest=cf.load_full()
    train_s,test_s=cf.split_full(stories);train_s=train_s[:50];test_s=test_s[:10]
    tok=bpe.train_bpe(train_s,vocab_size=args.vocab)
    T,d,L,H=args.T,args.d,args.layers,args.heads
    def chunks(texts):
        ids=[]
        for t in texts:ids.extend(bpe.encode(t,tok));ids.extend(bpe.encode("\n\n",tok))
        usable=len(ids)//T*T
        return np.array(ids[:usable],np.int64).reshape(-1,T)
    train_ids=chunks(train_s);val=chunks(test_s)
    rng=np.random.default_rng(42);val=val[rng.choice(len(val),min(64,len(val)),replace=False)]
    V=tok["vocab_size"];mask_id=V
    P=init_params(V+1,T,d,L,H,seed=args.seed)
    print(f"corpus sha256={digest} tokenizer_vocab={V} mask_id={mask_id} train_windows={len(train_ids)} validation_windows={len(val)}")
    P,teacher,predictor,report=train(P,train_ids,val,(T,d,L,H),mask_id,1 if args.quick else args.epochs,args.max_steps,args.lr,args.seed,args.stability_weight,args.variance_weight)
    report["gate"]=quality_gate(report)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    metric_path=args.out.with_suffix(".metrics.json" if report["gate"] else ".rejected.metrics.json")
    metric_path.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in report.items() if k!="trace"},indent=2),flush=True)
    if not report["gate"]:raise RuntimeError("JEPA validation rejected; previous checkpoint preserved")
    arrays={k:v for k,v in P.items() if isinstance(v,np.ndarray)}
    arrays.update(predictor_W=predictor["W"],predictor_b=predictor["b"])
    arrays["meta"]=np.array(json.dumps({"T":T,"d":d,"L":L,"H":H,"V":V+1,"tokenizer_vocab":V,"mask_id":mask_id,"encoder":"causal-context","predictor":"training-only","checkpoint":"experimental; EMA not persisted; no resume"}))
    args.out.parent.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(args.out,**arrays)
    args.out.with_suffix(".tokenizer.json").write_text(json.dumps(tok,separators=(",",":")),encoding="utf-8")
    print("saved",args.out,args.out.stat().st_size)


if __name__=="__main__":
    main()
