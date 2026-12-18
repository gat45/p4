"""Frozen-encoder ALGO adapter: no change to shared world-model parameters.
Compare linear, small nonlinear head, and final+mean token pooling.
Synthetic typed routing, oracle operands, no general language parsing.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import argparse,json,math,time
from pathlib import Path
import numpy as np
import bpe,jepa_encoder as j
from . import pmax_lab as p,sigreg_lab as s,p4_algo_train as base

def data(tok,lo,hi,style):
    # Independent template/operand combination for second audit.
    rows=[]
    for a in range(lo,hi):
        for b in range(lo,hi):
            for op,sym in enumerate(base.OPS):
                for t in (0,1):
                    prompt=(f"M4 {a:02d}/{b:02d} : {sym}?" if t==0 else f"{sym}:{a:02d};{b:02d} reste4?")
                    ids=bpe.encode(prompt,tok)
                    if len(ids)>32:raise ValueError(prompt)
                    rows.append((ids+[0]*(32-len(ids)),len(ids)-1,base.oracle(op,a,b),op,a,b))
    return dict(x=np.asarray([r[0] for r in rows],np.int64),pos=np.asarray([r[1] for r in rows]),answer=np.asarray([r[2] for r in rows]),op=np.asarray([r[3] for r in rows]),a=np.asarray([r[4] for r in rows]),b=np.asarray([r[5] for r in rows]))
def features(Q,D,cfg,pool):
    rows=[]
    for i in range(0,len(D["x"]),64):
        x=D["x"][i:i+64];pos=D["pos"][i:i+64];h=j.encode(Q,x,*cfg);last=h[np.arange(len(x)),pos]
        if pool:
            mask=np.arange(x.shape[1])[None,:]<=pos[:,None];mean=(h*mask[:,:,None]).sum(1)/(pos[:,None]+1)
            rows.append(np.concatenate([last,mean.astype(np.float32)],axis=1))
        else:rows.append(last)
    return np.concatenate(rows)
def init(d,seed,mlp):
    rng=np.random.default_rng(seed+333)
    if not mlp:return base.head_init(d,seed)
    return dict(H=rng.normal(0,1/math.sqrt(d),(d,32)).astype(np.float32),h=np.zeros(32,np.float32),**base.head_init(32,seed))
def forward(x,H):
    if "H" in H:return np.maximum(x@H["H"]+H["h"],0)
    return x
def gradients(x,H,a,op):
    y=forward(x,H);loss,dy,g,_,_=base.head_loss(y,H,a,op)
    if "H" in H:
        dz=dy*(y>0);g.update(H=x.T@dz,h=dz.sum(0))
    return loss,g
def fit(x,D,seed,steps,mlp):
    H=init(x.shape[1],seed,mlp);m={k:np.zeros_like(v) for k,v in H.items()};v=p.cp(m);rng=np.random.default_rng(seed+444);trace=[]
    for t in range(1,steps+1):
        ids=rng.integers(len(x),size=32);loss,g=gradients(x[ids],H,D["answer"][ids],D["op"][ids]);norm=math.sqrt(sum(float(np.sum(z*z)) for z in g.values()));clip=min(1.,1./max(norm,1e-12))
        if not np.isfinite(loss+norm):raise ValueError("nonfinite")
        for k in H:
            z=clip*g[k];m[k]=.9*m[k]+.1*z;v[k]=.999*v[k]+.001*z*z;H[k]-=.003*(m[k]/(1-.9**t))/(np.sqrt(v[k]/(1-.999**t))+1e-8)
        trace.append(dict(step=t,loss=loss,grad_norm=norm))
    return H,trace
def evaluate(x,D,H):
    h=forward(x,H);pa=(h@H["A"]+H["a"]).argmax(1);po=(h@H["O"]+H["o"]).argmax(1)
    routed=np.array([base.oracle(int(op),int(a),int(b)) for op,a,b in zip(po,D["a"],D["b"])])
    return dict(answer_accuracy=float((pa==D["answer"]).mean()),answer_balanced_accuracy=float(np.mean([(pa[D["answer"]==k]==k).mean() for k in range(4)])),route_accuracy=float((po==D["op"]).mean()),routed_answer_oracle_operands=float((routed==D["answer"]).mean()),rows=len(pa))
def run(out,seeds,steps):
    seq,dev,audit,mid,digest,tok=s.fresh_data(True);cfg=(32,64,2,4)
    T=base.data(tok,0,16,(0,1));D=base.data(tok,16,20,(0,1))
    A=base.data(tok,44,56,(0,1));B=data(tok,56,68,1)
    rows=[];ret=[]
    for seed in seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
        P,Y,W,_,_=p.fit(ref,ref,pred,seq,cfg,mid,seed,"shared",48,reg=.15,regularizer=s.floor60)
        for bits in (2,3):
            parent,_,w,_,_=p.fit(P,Y,W,seq,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=s.floor60)
            before=p.cp(parent);Q=p.mixed.quantize(parent,p.qprofile(parent,bits))
            qbefore=p.cp(Q)
            d0=base.retention(parent,ref,w,dev,cfg,mid,bits,12345)
            baseline=base.retention(ref,ref,pred,dev,cfg,mid,bits,12345)
            # Parent not updated; independent head means exact retained state.
            for name,pool,mlp in (("linear",False,False),("mlp_last",False,True),("mlp_pool",True,True)):
                x=features(Q,T,cfg,pool);xd=features(Q,D,cfg,pool);H,trace=fit(x,T,seed,steps,mlp)
                # Round adapter to FP16 storage before evaluating (float activations).
                H={k:v.astype(np.float16).astype(np.float32) for k,v in H.items()}
                changed=sum(int(np.count_nonzero(parent[k]!=before[k])) for k in parent)+sum(int(np.count_nonzero(Q[k]!=qbefore[k])) for k in Q)
                assert changed==0;d1=base.retention(parent,ref,w,dev,cfg,mid,bits,12345)
                row=dict(seed=seed,bits=bits,method=name,dev=evaluate(xd,D,H),gate=base.guarded(d1,d0,p.gate(d1,baseline)),adapter_payload=sum(v.size*2 for v in H.values()),encoder_unchanged=True,trace=trace)
                rows.append(row);ret.append((Q,H,pool))
                print(json.dumps({k:v for k,v in row.items() if k!="trace"},allow_nan=False),flush=True)
    for row,(Q,H,pool) in zip(rows,ret):
        row["audit_A"]=evaluate(features(Q,A,cfg,pool),A,H);row["audit_B"]=evaluate(features(Q,B,cfg,pool),B,H)
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,rows=rows,steps=steps,train="0..15 templates 0/1",dev="16..19 templates 0/1",audit_A="44..55 old templates",audit_B="56..67 two new templates",note="frozen encoder, adapter FP16; oracle structured operands; independent exact examples within synthetic family"),indent=2,allow_nan=False)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--seeds",type=int,nargs="+",default=[42,43,44]);a.add_argument("--steps",type=int,default=128);v=a.parse_args()
    if not 1<=v.steps<=256 or not 1<=len(v.seeds)<=5 or len(set(v.seeds))!=len(v.seeds):a.error("bounded")
    run(v.out,v.seeds,v.steps)
