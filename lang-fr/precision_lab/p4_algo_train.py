"""Bounded verified ALGO/math supervision and retention control.
Two heads: answer mod 4 and operation routing. Operands for the routed
tool are oracle structured fields, not parsed from arbitrary natural text.
No external teacher or weights saved. Training-only candidate evaluation.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,ctypes,json,math,subprocess,tempfile,time
from pathlib import Path
import numpy as np
import bpe,jepa_encoder as j,transformer as tr
from . import pmax_lab as p,sigreg_lab as s
OPS=("+","-","*","min","max","xor")
def oracle(op,a,b):
    if op not in range(6) or not 0<=a<=99 or not 0<=b<=99:raise ValueError("outside typed grammar")
    return (a+b,a-b,a*b,min(a,b),max(a,b),a^b)[op]%4
def data(tok,lo,hi,templates):
    rows=[]
    for a in range(lo,hi):
        for b in range(lo,hi):
            for op,sym in enumerate(OPS):
                for t in templates:
                    text=(f"M4:{sym} {a:02d},{b:02d}?" if t==0 else f"{a:02d} {sym} {b:02d} mod4?" if t==1 else f"Modulo quatre: {a:02d} {sym} {b:02d}?" if t==2 else f"Resultat {sym}({a:02d},{b:02d})%4?")
                    ids=bpe.encode(text,tok)
                    if len(ids)>32:raise ValueError(text)
                    rows.append((ids+[0]*(32-len(ids)),len(ids)-1,oracle(op,a,b),op,a,b))
    return dict(x=np.asarray([r[0] for r in rows],np.int64),pos=np.asarray([r[1] for r in rows]),answer=np.asarray([r[2] for r in rows]),op=np.asarray([r[3] for r in rows]),a=np.asarray([r[4] for r in rows]),b=np.asarray([r[5] for r in rows]))
def ce(z,y):
    zz=z-z.max(axis=1,keepdims=True);lp=zz-np.log(np.exp(zz).sum(axis=1,keepdims=True))
    g=np.exp(lp);g[np.arange(len(y)),y]-=1
    return -float(lp[np.arange(len(y)),y].mean()),g/len(y)
def head_init(d,seed):
    rng=np.random.default_rng(seed+333)
    return dict(A=rng.normal(0,.01,(d,4)).astype(np.float32),a=np.zeros(4,np.float32),O=rng.normal(0,.01,(d,6)).astype(np.float32),o=np.zeros(6,np.float32))
def head_loss(h,H,answer,op):
    l,da=ce(h@H["A"]+H["a"],answer);m,do=ce(h@H["O"]+H["o"],op)
    return l+m,da@H["A"].T+do@H["O"].T,dict(A=h.T@da,a=da.sum(0),O=h.T@do,o=do.sum(0)),l,m
def representations(Q,D,cfg):
    return np.concatenate([j.encode(Q,D["x"][i:i+64],*cfg)[np.arange(len(D["x"][i:i+64])),D["pos"][i:i+64]] for i in range(0,len(D["x"]),64)])
def fit(parent,train,story,cfg,bits,seed,method,steps):
    P=p.cp(parent);H=head_init(cfg[1],seed);rng=np.random.default_rng(seed+444);keys=[k for k in P if k!="ema_decay"];profile=p.qprofile(P,bits)
    Q0=p.mixed.quantize(P,profile);pre=representations(Q0,train,cfg) if method=="frozen" else None
    hstates={k:(np.zeros_like(v),np.zeros_like(v)) for k,v in H.items()};pstates={k:(np.zeros_like(P[k]),np.zeros_like(P[k])) for k in keys};trace=[]
    start=time.monotonic()
    def update(params,g,states,lr,t,norm):
        c=min(1.,1./max(norm,1e-12))
        for k,(m,v) in states.items():
            gg=c*g[k];m[:]=.9*m+.1*gg;v[:]=.999*v+.001*gg**2
            params[k]-=lr*(m/(1-.9**t))/(np.sqrt(v/(1-.999**t))+1e-8)
    for step in range(1,steps+1):
        ids=rng.integers(len(train["x"]),size=32);pos=train["pos"][ids];x=train["x"][ids];a=train["answer"][ids];op=train["op"][ids]
        replay=story[rng.integers(len(story),size=4)] # same RNG schedule
        if method=="frozen":
            loss,_,hg,la,lo=head_loss(pre[ids],H,a,op);g=None;lr=0.
        else:
            Q=p.mixed.quantize(P,profile);hg={}
            def obj(h):
                loss,dh,gg,la,lo=head_loss(h[np.arange(len(h)),pos],H,a,op)
                hg.update(gg);out=np.zeros_like(h);out[np.arange(len(h)),pos]=dh
                return loss,out
            loss,g=tr.loss_and_grad(Q,x,np.zeros_like(x),*cfg,4*cfg[1],language_weight=0.,hidden_objective=obj)
            # Retain exact parent latent geometry on separate story windows.
            lr=0.
            if method=="replay":
                y=j.encode(Q0,replay,*cfg)
                def keep(h):
                    diff=h-y
                    return float(2*np.mean(diff**2)),4*diff/diff.size
                lr,rg=tr.loss_and_grad(Q,replay,np.zeros_like(replay),*cfg,4*cfg[1],language_weight=0.,hidden_objective=keep)
                g={k:g[k]+rg[k] for k in keys}
        gnorm=math.sqrt(sum(float(np.sum(v*v)) for v in hg.values())+(sum(float(np.sum(g[k]**2)) for k in keys) if g is not None else 0.))
        if not np.isfinite(gnorm+loss+lr):raise ValueError("nonfinite")
        update(H,hg,hstates,.003,step,gnorm)
        if g is not None:update(P,g,pstates,.00015,step,gnorm)
        trace.append(dict(step=step,task_loss=loss,replay_loss=lr,grad_norm=gnorm))
    return P,H,trace,time.monotonic()-start
def assess(P,H,D,cfg,bits):
    Q=p.mixed.quantize(P,p.qprofile(P,bits));h=representations(Q,D,cfg)
    pa=(h@H["A"]+H["a"]).argmax(1);po=(h@H["O"]+H["o"]).argmax(1)
    routed=np.array([oracle(int(op),int(a),int(b)) for op,a,b in zip(po,D["a"],D["b"])])
    return dict(answer_accuracy=float((pa==D["answer"]).mean()),answer_balanced_accuracy=float(np.mean([(pa[D["answer"]==k]==k).mean() for k in range(4)])),route_accuracy=float((po==D["op"]).mean()),routed_answer_oracle_operands=float((routed==D["answer"]).mean()),rows=len(pa))
def retention(P,ref,W,X,cfg,mid,bits,seed):
    Q=p.mixed.quantize(P,p.qprofile(P,bits))
    return dict(native=p.evaluate(Q,Q,W,X,cfg,mid,seed),fixed=p.evaluate(Q,ref,W,X,cfg,mid,seed))
def guarded(metrics,base,original):
    a=metrics["native"];b=base["native"];f=metrics["fixed"];fb=base["fixed"]
    # Preserve old QAT guard plus bounded degradation against parent.
    checks=dict(original_gate=original,retention_retrieval=a["retrieval"]>=b["retrieval"]-.05,fixed_mse=f["mse"]<=fb["mse"]+.025,context_std=a["context_std"]>=.9*b["context_std"],context_rank=a["context_rank"]>=.9*b["context_rank"],target_std=a["target_std"]>=.9*b["target_std"],target_rank=a["target_rank"]>=.9*b["target_rank"])
    return dict(pass_all=all(checks.values()),checks=checks)
def c_tool():
    with tempfile.TemporaryDirectory() as tmp:
        so=Path(tmp)/"algo.so";src=Path(__file__).with_name("p4_algo.c")
        subprocess.run(["cc","-Wall","-Wextra","-Werror","-O2","-fPIC","-shared",str(src),"-o",str(so)],check=True)
        f=ctypes.CDLL(str(so)).p4_algo_mod4;f.argtypes=[ctypes.c_uint,ctypes.c_int,ctypes.c_int,ctypes.POINTER(ctypes.c_int)];f.restype=ctypes.c_int
        result=ctypes.c_int();n=0
        for op in range(6):
            for a in range(100):
                for b in range(100):
                    assert f(op,a,b,ctypes.byref(result))==0 and result.value==oracle(op,a,b);n+=1
        for op,a,b in [(6,0,0),(0,-1,0),(0,0,100)]:assert f(op,a,b,ctypes.byref(result))!=0
        assert f(0,0,0,None)!=0
        return dict(cases=n,failures=0,invalid_cases=4)
def run(out,seeds,steps):
    story,dev,audit,mid,digest,tok=s.fresh_data(True);cfg=(32,64,2,4)
    T=data(tok,0,16,(0,1));D=data(tok,16,20,(0,1));A=data(tok,20,32,(0,1));B=data(tok,32,44,(2,3))
    rows=[];ret=[];tool=c_tool()
    for seed in seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
        P,Y,W,_,_=p.fit(ref,ref,pred,story,cfg,mid,seed,"shared",48,reg=.15,regularizer=s.floor60)
        for bits in (2,3):
            parent,_,w,_,_=p.fit(P,Y,W,story,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=s.floor60)
            base=retention(parent,ref,w,dev,cfg,mid,bits,12345);initial=retention(ref,ref,pred,dev,cfg,mid,bits,12345)
            for mode in ("frozen","qat","replay"):
                pp,h,trace,seconds=fit(parent,T,story,cfg,bits,seed,mode,steps)
                m=retention(pp,ref,w,dev,cfg,mid,bits,12345)
                g=guarded(m,base,p.gate(m,initial))
                row=dict(seed=seed,bits=bits,method=mode,dev_math=assess(pp,h,D,cfg,bits),dev_retention=m,dev_parent=base,gate=g,trace=trace,seconds=seconds)
                rows.append(row);ret.append((pp,h,ref,w))
                print(json.dumps({k:v for k,v in row.items() if k!="trace"},allow_nan=False),flush=True)
                Path(out).with_suffix(".progress.json").write_text(json.dumps(rows,allow_nan=False)+"\n")
    for row,(pp,h,ref,w) in zip(rows,ret):
        bits=row["bits"];row["audit_math_same_template"]=assess(pp,h,A,cfg,bits);row["audit_math_new_template"]=assess(pp,h,B,cfg,bits);row["audit_retention"]=retention(pp,ref,w,audit,cfg,mid,bits,54321)
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,rows=rows,tool=tool,steps=steps,train="operands 0..15 templates 0/1",dev="16..19 templates 0/1",audit_A="20..31 templates 0/1",audit_B="32..43 templates 2/3",note="oracle typed operands for routed evaluation; no NL parsing or general maths; no export/weights"),indent=2,allow_nan=False)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--steps",type=int,default=96);a.add_argument("--seeds",type=int,nargs="+",default=[42,43,44]);v=a.parse_args()
    if not 1<=v.steps<=256 or not 1<=len(v.seeds)<=5 or len(set(v.seeds))!=len(v.seeds):a.error("bounded")
    run(v.out,v.seeds,v.steps)
