"""Frozen ridge probe for parity of exact arithmetic; no language generation.
Operand ranges are disjoint and prompts have fixed-width numerals.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import argparse,json
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf,jepa_encoder as j
from . import pmax_lab as p

def examples(tok,T,lo,hi):
    xs=[];ys=[]
    for a in range(lo,hi):
        for b in range(lo,hi):
            # Two known operations; balanced within each complete range.
            for op in ("+","*"):
                v=bpe.encode(f"Parite : {a:02d}{op}{b:02d} = ?",tok)
                if len(v)>T:raise ValueError("probe too long")
                xs.append((v+[0]*(T-len(v)),len(v)-1))
                ys.append((a+b if op=="+" else a*b)%2)
    return np.array([x for x,_ in xs]),np.array([i for _,i in xs]),np.array(ys)

def emb(P,D,cfg):
    ids,ix,_=D
    return np.concatenate([j.encode(P,ids[k:k+64],*cfg)[np.arange(len(ids[k:k+64])),ix[k:k+64]] for k in range(0,len(ids),64)])
def probe(P,train,test,cfg):
    x=emb(P,train,cfg).astype(np.float64);y=train[2]
    z=emb(P,test,cfg).astype(np.float64);t=test[2]
    mu=x.mean(0);sd=np.maximum(x.std(0),1e-4);x=(x-mu)/sd;z=(z-mu)/sd
    # Class-weighted ridge with intercept, alpha fixed in advance.
    x=np.column_stack([x,np.ones(len(x))]);z=np.column_stack([z,np.ones(len(z))])
    ww=np.where(y==1,.5/(y==1).mean(),.5/(y==0).mean())
    w=np.linalg.solve(x.T@(x*ww[:,None])+np.diag([10.]*(x.shape[1]-1)+[1e-6]),x.T@(ww*y))
    pred=(z@w)>=.5
    sens=float((pred[t==1]==1).mean());spec=float((pred[t==0]==0).mean())
    return dict(balanced_accuracy=(sens+spec)/2,accuracy=float((pred==t).mean()),sensitivity=sens,specificity=spec,n=len(t))

def run(out):
    seq,_,_,mid,digest=p.data();cfg=(32,64,2,4)
    stories,_=cf.load_full();tok=bpe.train_bpe(stories[:50],257)
    train=examples(tok,32,0,10);test=examples(tok,32,10,20)
    rows=[]
    for seed in (42,43,44):
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed)
        for mode,reg in (("initial",0),("ema",.3),("symmetric",.15),("shared",.15)):
            P=ref if mode=="initial" else p.fit(ref,ref,p.pred_init(cfg[1]),seq,cfg,mid,seed,mode,48,reg=reg)[0]
            for bits in (0,2,3):
                Q=p.mixed.quantize(P,p.qprofile(P,bits)) if bits else P
                row=dict(seed=seed,mode=mode,bits=bits,**probe(Q,train,test,cfg));rows.append(row);print(row,flush=True)
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,train_operands="00..09",test_operands="10..19",operations=["+","*"],rows=rows,definition="linear probe, balanced accuracy; not arithmetic generation or proof"),indent=2)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);run(a.parse_args().out)
