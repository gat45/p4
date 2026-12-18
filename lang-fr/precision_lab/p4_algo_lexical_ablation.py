"""Discriminant: operation routing without JEPA. Same examples and optimizer
as the combined hidden+lexical route experiment. Dev selects before audits."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,json
from pathlib import Path
from . import p4_algo_generalize as g,sigreg_lab as s

def run(out,seeds,steps):
    _,_,_,_,digest,tok=s.fresh_data(True)
    v=g.make_data(tok,0,16,range(8),102,288)
    d=g.make_data(tok,16,24,(8,9),103,128)
    a=g.make_data(tok,68,80,(10,11,12,13),104,216)
    b=g.make_data(tok,80,92,(14,15),105,216,"novel")
    x,xd,xa,xb=[g.lex(q["text"]) for q in (v,d,a,b)]
    rows=[];ret=[]
    for seed in seeds:
        hs=[]
        for runid,lr in enumerate((.015,.025,.04)):
            h,_=g.fit(x,v["op"],seed,runid,steps,lr);hs.append(h)
        best,selected,greedy=g.soup(hs,xd,d)
        for name,h in (("lexical_only_best",hs[best]),("lexical_only_uniform",g.average(hs)),("lexical_only_greedy",greedy)):
            h=g.pack(h);t=g.calibrate(xd,d,h);rows.append(dict(seed=seed,method=name,dev=g.score(xd,d,h,t),payload=sum(q.size*2 for q in h.values()),spectrum=g.spectral(h),selected=selected if name.endswith("greedy") else [best] if name.endswith("best") else None));ret.append((h,t))
    for row,(h,t) in zip(rows,ret):row["audit_A"]=g.score(xa,a,h,t);row["audit_B"]=g.score(xb,b,h,t)
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,rows=rows,steps=steps,note="Lexical-only generic hashed features; no JEPA or quantization dependence."),allow_nan=False,indent=2)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--seeds",type=int,nargs="+",default=[42,43,44]);p.add_argument("--steps",type=int,default=256);a=p.parse_args()
    if not 1<=a.steps<=512 or not 1<=len(a.seeds)<=5 or len(set(a.seeds))!=len(a.seeds):p.error("bounded")
    run(a.out,a.seeds,a.steps)
