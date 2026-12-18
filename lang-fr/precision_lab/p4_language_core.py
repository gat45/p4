"""Language-first tiny decoder ablation, no D2/SOSC/JEPA.
Shared weight recurrence across depth is not recurrence across token time.
All training on fixed local French corpus; no promotion or hardware claims.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,hashlib,json,math,time
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf,transformer as tr,gru_token as gr
from . import mixed
# name, architecture, width, depth, shared
ARMS=(("wide_one","transformer",48,1,False),("wide_shared3","transformer",48,3,True),
      ("wide_dense3","transformer",48,3,False),("narrow_dense3","transformer",32,3,False),
      ("gru_tied","gru",56,1,True))
T=32;VOCAB=512

def source_key(k,shared):
    if shared and "_" in k and k.rsplit("_",1)[1].isdigit():return k.rsplit("_",1)[0]+"_0"
    return k
def init(arm,seed):
    _,kind,d,L,shared=arm
    if kind=="gru":
        p=gr.init_params(VOCAB,d,d,seed);p.pop("Wo");return p
    p=tr.init_params(VOCAB,T,d,L,4,2*d,seed)
    return {k:v for k,v in p.items() if k==source_key(k,shared)}
def expand(P,arm):
    _,kind,d,L,shared=arm
    if kind=="gru":return {**P,"Wo":P["E"].T}
    if not shared:return P
    return {**P,**{k.rsplit("_",1)[0]+"_"+str(l):v for k,v in P.items() if k.endswith("_0") for l in range(1,L)}}
def logits(P,arm,x):
    _,kind,d,L,_=arm;Q=expand(P,arm)
    return gr.forward(Q,x) if kind=="gru" else tr.forward(Q,x,T,d,L,4,2*d)
def grads(P,arm,x,y):
    _,kind,d,L,shared=arm;Q=expand(P,arm)
    if kind=="gru":
        loss,g=gr.loss_and_grad_impl(Q,x,y);g["E"]+=g.pop("Wo").T;return loss,g
    loss,g=tr.loss_and_grad(Q,x,y,T,d,L,4,2*d)
    if shared:
        G={k:np.zeros_like(v) for k,v in P.items()}
        for k,v in g.items():G[source_key(k,True)]+=v
        return loss,G
    return loss,g
def profile(P,bits):return {k:(bits,32) for k,v in P.items() if v.ndim==2}
def q(P,bits):return mixed.quantize(P,profile(P,bits)) if bits else P
def payload(P,bits):
    if not bits:return sum(v.nbytes for v in P.values())
    return mixed.payload(P,profile(P,bits),sum(v.nbytes for v in P.values() if v.ndim!=2))
def step_train(P,arm,train,seed,steps,batch,lr,bits=0):
    P={k:v.copy() for k,v in P.items()};m={k:np.zeros_like(v) for k,v in P.items()};v={k:np.zeros_like(a) for k,a in P.items()}
    rng=np.random.default_rng(seed);history=[]
    for i in range(1,steps+1):
        a=train[rng.integers(len(train),size=batch)];loss,g=grads(q(P,bits),arm,a[:,:-1],a[:,1:])
        norm=math.sqrt(sum(float(np.sum(t*t)) for t in g.values()))
        if not math.isfinite(loss+norm):raise ValueError("nonfinite")
        clip=min(1.,1./max(norm,1e-12))
        for k in P:
            z=g[k]*clip;m[k]=.9*m[k]+.1*z;v[k]=.999*v[k]+.001*z*z
            P[k]-=lr*(m[k]/(1-.9**i))/(np.sqrt(v[k]/(1-.999**i))+1e-8)
        history.append(loss)
    return P,history
def metrics(P,arm,data):
    nll=correct=nt=0
    for i in range(0,len(data),8):
        a=data[i:i+8];y=a[:,1:].ravel();z=logits(P,arm,a[:,:-1]).reshape(len(y),-1)
        z=z-z.max(1,keepdims=True)
        nll+=float((np.log(np.exp(z).sum(1))-z[np.arange(len(y)),y]).sum(dtype=np.float64))
        correct+=int((z.argmax(1)==y).sum());nt+=len(y)
    return dict(nll=nll/nt,ppl=math.exp(nll/nt),top1=correct/nt,tokens=nt)
def window(stories,tok):
    rows=[]
    for s in stories:
        ids=bpe.encode(s,tok)
        rows.extend(tuple(ids[i:i+T+1]) for i in range(0,len(ids)-T,T+1))
    return np.array(list(dict.fromkeys(rows)),np.int64)
def run(out,seeds,steps,qat_steps):
    stories,digest=cf.load_full();tok=bpe.train_bpe(stories[:200],VOCAB)
    train=window(stories[:200],tok);dev=window(stories[760:840],tok);test=window(stories[900:1000],tok)
    known=set(map(tuple,train));dev=np.array([r for r in dev if tuple(r) not in known])
    known.update(map(tuple,dev));test=np.array([r for r in test if tuple(r) not in known])
    dev=dev[np.random.default_rng(2026121831).choice(len(dev),128,replace=False)]
    test=test[np.random.default_rng(2026121832).choice(len(test),256,replace=False)]
    res=dict(corpus_sha256=digest,seed_list=seeds,steps=steps,qat_steps=qat_steps,batch=8,tokenizer_vocab=VOCAB,context=T,
             train_windows=len(train),dev_windows=len(dev),test_windows=len(test),split_sha={k:hashlib.sha256(a.tobytes()).hexdigest() for k,a in (("train",train),("dev",dev),("test",test))},
             notes="New model training, reused existing corpus holdout; no external human corpus, no MCU runtime. All models LM CE only. QAT STE fixed budget; no promotion.",rows=[])
    for seed in seeds:
        for arm in ARMS:
            name,kind,d,L,shared=arm
            begin=time.monotonic();P,trace=step_train(init(arm,seed),arm,train,seed,steps,8,.002)
            base=metrics(P,arm,dev)
            # FP conditional on same data, all precision evaluations independent.
            row=dict(seed=seed,arm=name,width=d,depth=L,params=sum(v.size for v in P.values()),train_seconds=time.monotonic()-begin,
                     state_bytes_fp16=2*d if kind=="gru" else 2*2*L*d*T,trace=trace,variants={})
            continuation=None
            if qat_steps:continuation,ctrace=step_train(P,arm,train,seed+10000,qat_steps,8,.0004)
            for bits in (0,2,3,4):
                M=q(P,bits)
                row["variants"]["fp32" if not bits else "ptq"+str(bits)]=dict(payload=payload(P,bits),dev=metrics(M,arm,dev),test=metrics(M,arm,test))
                if bits in (2,3) and qat_steps:
                    control=q(continuation,bits);row["variants"]["fp_cont_ptq"+str(bits)]=dict(payload=payload(P,bits),dev=metrics(control,arm,dev),test=metrics(control,arm,test),trace=ctrace)
                    M,t=step_train(P,arm,train,seed+10000,qat_steps,8,.0004,bits)
                    M=q(M,bits);row["variants"]["qat"+str(bits)]=dict(payload=payload(P,bits),dev=metrics(M,arm,dev),test=metrics(M,arm,test),trace=t)
            res["rows"].append(row)
            Path(out).write_text(json.dumps(res,allow_nan=False,separators=(",",":"))+"\n")
            print(seed,name,row["params"],{k:round(v["test"]["ppl"],2) for k,v in row["variants"].items()},flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--seeds",type=int,nargs="+",default=[60,61,62]);a.add_argument("--steps",type=int,default=128);a.add_argument("--qat-steps",type=int,default=24);args=a.parse_args()
    if not 1<=len(args.seeds)<=5 or len(set(args.seeds))!=len(args.seeds) or not 1<=args.steps<=1000 or not 0<=args.qat_steps<=200:a.error("bounded")
    run(args.out,args.seeds,args.steps,args.qat_steps)
