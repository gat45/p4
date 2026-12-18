"""Fresh seed D2 ablation: original .50 variance floor versus revised .60.
No audit selection; same data, budget, learning rates, quantizer and mask RNG.
All results host only, synthetic new narratives and random-token controls.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,json,hashlib
from pathlib import Path
import numpy as np
import jepa_encoder as j
from . import pmax_lab as p,sigreg_lab as s,p4_algo_train as base,p4_claim_audit as audit

def run(out,seeds):
    train,dev,prior,mid,digest,tok=s.fresh_data(True);cfg=(32,64,2,4)
    domains=audit.new_windows(tok,mid)
    known=set(map(tuple,train))|set(map(tuple,dev))|set(map(tuple,prior))
    assert all(not known&set(map(tuple,v)) for v in domains.values())
    domains={"dev":dev,**domains}
    rows=[]
    for seed in seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
        for method,regfn in (("floor50",None),("floor60",s.floor60)):
            P,Y,W,_,_=p.fit(ref,ref,pred,train,cfg,mid,seed,"shared",48,reg=.15,regularizer=regfn)
            for bits in (2,3):
                parent,_,w,_,_=p.fit(P,Y,W,train,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=regfn)
                result={}
                for name,X in domains.items():
                    m=base.retention(parent,ref,w,X,cfg,mid,bits,12345);b=base.retention(ref,ref,pred,X,cfg,mid,bits,12345)
                    result[name]=dict(metrics=m,base=b,gate=s.gate_detail(m,b))
                row=dict(seed=seed,bits=bits,method=method,results=result);rows.append(row)
                print(json.dumps(dict(seed=seed,bits=bits,method=method,gates={k:v["gate"]["pass"] for k,v in result.items()},retrieval={k:v["metrics"]["native"]["retrieval"] for k,v in result.items()}),allow_nan=False),flush=True)
                Path(out).with_suffix(".progress.json").write_text(json.dumps(rows,allow_nan=False,separators=(",",":"))+"\n")
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,seed_list=seeds,cfg=cfg,rows=rows,domain_sha256={k:hashlib.sha256(v.tobytes()).hexdigest() for k,v in domains.items()},note="matched floor-only ablation; dev reused but 3 new seeds; synthetic narrative and random-token domains independent of training, no semantic claim"),allow_nan=False,separators=(",",":"))+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--seeds",type=int,nargs="+",default=[47,48,49]);v=a.parse_args()
    if not 1<=len(v.seeds)<=5 or len(set(v.seeds))!=len(v.seeds):a.error("bounded")
    run(v.out,v.seeds)
