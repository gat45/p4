"""Small bounded minGRU-inspired cell, not a reproduction of Feng et al.
Same tied embedding and language CE as p4_language_core. Gates depend on x.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,json,math,hashlib,time
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf
from . import mixed,p4_language_core as lab

def init(seed,d=72,V=512):
    r=np.random.default_rng(seed)
    return dict(E=r.normal(0,.1,(V,d)).astype(np.float32),Wz=r.normal(0,1/math.sqrt(d),(d,d)).astype(np.float32),
                Wc=r.normal(0,1/math.sqrt(d),(d,d)).astype(np.float32),bz=np.zeros(d,np.float32),bc=np.zeros(d,np.float32),bo=np.zeros(V,np.float32))
def forward(P,ids,cache=False):
    x=P["E"][ids];gate=x@P["Wz"]+P["bz"];e=np.exp(-np.abs(gate));z=np.where(gate>=0,1/(1+e),e/(1+e));c=np.tanh(x@P["Wc"]+P["bc"])
    h=np.zeros_like(x);prev=np.zeros_like(x[:,0])
    for t in range(ids.shape[1]):
        prev=(1-z[:,t])*prev+z[:,t]*c[:,t];h[:,t]=prev
    out=h@P["E"].T+P["bo"]
    return (out,x,z,c,h) if cache else out
def grads(P,ids,y):
    out,x,z,c,h=forward(P,ids,True);log=out-out.max(-1,keepdims=True)
    exp=np.exp(log);pro=exp/exp.sum(-1,keepdims=True)
    loss=float((np.log(exp.sum(-1))-np.take_along_axis(log,y[...,None],-1)[...,0]).mean())
    dl=pro.copy();np.put_along_axis(dl,y[...,None],np.take_along_axis(dl,y[...,None],-1)-1,-1);dl/=y.size
    G={k:np.zeros_like(v) for k,v in P.items()};G["E"]+=dl.reshape(-1,dl.shape[-1]).T@h.reshape(-1,h.shape[-1]);G["bo"]=dl.sum((0,1))
    dh=dl@P["E"];future=np.zeros_like(h[:,0]);dx=np.zeros_like(x)
    for t in reversed(range(ids.shape[1])):
        u=dh[:,t]+future;p=h[:,t-1] if t else np.zeros_like(future)
        dz=u*(c[:,t]-p)*z[:,t]*(1-z[:,t]);dc=u*z[:,t]*(1-c[:,t]**2)
        G["Wz"]+=x[:,t].T@dz;G["Wc"]+=x[:,t].T@dc;G["bz"]+=dz.sum(0);G["bc"]+=dc.sum(0)
        dx[:,t]=dz@P["Wz"].T+dc@P["Wc"].T;future=u*(1-z[:,t])
    np.add.at(G["E"],ids,dx);return loss,G
def fit(P,train,seed,steps,lr,bits=0):
    P={k:v.copy() for k,v in P.items()};m={k:np.zeros_like(v) for k,v in P.items()};v={k:np.zeros_like(a) for k,a in P.items()}
    rng=np.random.default_rng(seed);history=[]
    for i in range(1,steps+1):
        a=train[rng.integers(len(train),size=8)];loss,g=grads(lab.q(P,bits),a[:,:-1],a[:,1:])
        norm=math.sqrt(sum(float(np.sum(t*t)) for t in g.values()))
        if not math.isfinite(loss+norm):raise ValueError("nonfinite")
        clip=min(1.,1./max(norm,1e-12))
        for k in P:
            z=g[k]*clip;m[k]=.9*m[k]+.1*z;v[k]=.999*v[k]+.001*z*z
            P[k]-=lr*(m[k]/(1-.9**i))/(np.sqrt(v[k]/(1-.999**i))+1e-8)
        history.append(loss)
    return P,history
def metrics(P,data):
    nll=correct=nt=0
    for i in range(0,len(data),8):
        a=data[i:i+8];y=a[:,1:].ravel();z=forward(P,a[:,:-1]).reshape(len(y),-1);z=z-z.max(1,keepdims=True)
        nll+=float((np.log(np.exp(z).sum(1))-z[np.arange(len(y)),y]).sum(dtype=np.float64))
        correct+=int((z.argmax(1)==y).sum());nt+=len(y)
    return dict(nll=nll/nt,ppl=math.exp(nll/nt),top1=correct/nt,tokens=nt)
def run(out):
    stories,digest=cf.load_full();tok=bpe.train_bpe(stories[:200],lab.VOCAB)
    train=lab.window(stories[:200],tok);dev=lab.window(stories[760:840],tok);test=lab.window(stories[900:1000],tok)
    known=set(map(tuple,train));dev=np.array([r for r in dev if tuple(r) not in known])
    known.update(map(tuple,dev));test=np.array([r for r in test if tuple(r) not in known])
    dev=dev[np.random.default_rng(2026121831).choice(len(dev),128,replace=False)]
    test=test[np.random.default_rng(2026121832).choice(len(test),256,replace=False)]
    r=dict(corpus_sha256=digest,seed_list=[60,61,62],steps=128,qat_steps=24,batch=8,tokenizer_vocab=512,context=32,
           split_sha={k:hashlib.sha256(a.tobytes()).hexdigest() for k,a in (("train",train),("dev",dev),("test",test))},
           notes="Bounded tanh candidate, no recurrent gate matmul, no convolution or full minGRU paper reproduction. Same data/batches as core benchmark, new arm planned from literature after baseline started.",rows=[])
    for seed in r["seed_list"]:
        t=time.monotonic();P,trace=fit(init(seed),train,seed,128,.002)
        row=dict(seed=seed,arm="bounded_mingru",width=72,depth=1,params=sum(v.size for v in P.values()),train_seconds=time.monotonic()-t,state_bytes_fp16=144,trace=trace,variants={})
        continuation,ctrace=fit(P,train,seed+10000,24,.0004)
        for bits in (0,2,3,4):
            q=lab.q(P,bits);row["variants"]["fp32" if not bits else "ptq"+str(bits)]=dict(payload=lab.payload(P,bits),dev=metrics(q,dev),test=metrics(q,test))
            if bits in (2,3):
                control=lab.q(continuation,bits);row["variants"]["fp_cont_ptq"+str(bits)]=dict(payload=lab.payload(P,bits),dev=metrics(control,dev),test=metrics(control,test),trace=ctrace)
                M,trace=fit(P,train,seed+10000,24,.0004,bits);M=lab.q(M,bits);row["variants"]["qat"+str(bits)]=dict(payload=lab.payload(P,bits),dev=metrics(M,dev),test=metrics(M,test),trace=trace)
        r["rows"].append(row);Path(out).write_text(json.dumps(r,separators=(",",":"),allow_nan=False)+"\n")
        print(seed,row["params"],{k:round(v["test"]["ppl"],2) for k,v in row["variants"].items()},flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);run(a.parse_args().out)
