"""Deployment-matched tied encoder QAT ablation; both branches use the same Q.
Host simulation, FP32 activation/predictor, no binary or MCU benchmark.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import argparse,json
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf,jepa_encoder as j
from . import pmax_lab as p

def run(out):
    seq,dev,_,mid,digest=p.data(True);cfg=(32,64,2,4)
    stories,_=cf.load_full();tok=bpe.train_bpe(stories[:50],257)
    known={tuple(x) for x in seq};known.update(tuple(x) for x in dev)
    rows=[]
    for s in stories[950:970]:
        ids=bpe.encode(s,tok)
        rows.extend(tuple(ids[i:i+32]) for i in range(0,len(ids)-31,32))
    pool=np.array([v for v in dict.fromkeys(rows) if v not in known])
    audit=pool[np.random.default_rng(20261218).choice(len(pool),64,replace=False)]
    r=[];ret=[]
    def both(P,ref,W,X,bits,seed):
        Q=p.mixed.quantize(P,p.qprofile(P,bits))
        return {"native":p.evaluate(Q,Q,W,X,cfg,mid,seed),"fixed":p.evaluate(Q,ref,W,X,cfg,mid,seed)}
    for seed in (42,43,44):
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);w=p.pred_init(cfg[1])
        P,Y,W,_,_=p.fit(ref,ref,w,seq,cfg,mid,seed,"shared",48,reg=.15)
        for bits in (2,3):
            base=both(ref,ref,w,dev,bits,12345)
            for name,train_bits,bb in (("ptq_control",0,False),("student_qat",bits,False),("both_qat",bits,True)):
                q,y,v,trace,seconds=p.fit(P,Y,W,seq,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=train_bits,both_quantized=bb)
                a=both(q,ref,v,dev,bits,12345)
                ok=p.gate(a,base)
                row=dict(seed=seed,bits=bits,method=name,dev=a,dev_baseline=base,gate=ok,seconds=seconds,trace=trace)
                r.append(row);ret.append((q,ref,v))
                print({k:v for k,v in row.items() if k!="trace"},flush=True)
    for row,(q,ref,v) in zip(r,ret):
        row["audit"]=both(q,ref,v,audit,row["bits"],54321)
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,split="story 950:970 audit, dev 900:910, train 0:50; exact dedup against train and sampled dev",rows=r,notes="Both context and target quantized; floating predictor and activations; gate uses both-quantized native and fixed reference; no MCU"),indent=2,allow_nan=False)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);run(a.parse_args().out)
