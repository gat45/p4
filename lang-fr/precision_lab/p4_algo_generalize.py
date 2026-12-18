"""Frozen JEPA route-only adapter: paraphrase training, lexical feature ablation,
same-initialization model soup, and independent template/alias audits.
No arbitrary tool execution. Neural routing is experimental; only strict C parser executes.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,ctypes,hashlib,json,re,subprocess,tempfile
from pathlib import Path
import numpy as np
import bpe,jepa_encoder as j
from . import pmax_lab as p,sigreg_lab as s,p4_algo_train as base,p4_algo_adapter as old
ALIASES=(("+","plus","somme","ajoute"),("-","moins","difference","soustrais"),("*","fois","produit","multiplie"),("min","minimum","pluspetit"),("max","maximum","plusgrand"),("xor","exclusif","ouexclusif"))
NOVEL=("addition","soustraction","multiplication","lepluspetit","leplusgrand","xorbinaire")
TEMPLATES=(
 "m4: {o} {a},{b}?", "{a} {o} {b} mod4?", # previous-like
 "mod4 {o} {a} {b}", "m4 {a} {o} {b}",
 "{o} {a} {b} modulo 4", "modulo 4: {a} {o} {b}",
 "{o} de {a} et {b} mod4", "cherche {o} {a} {b} m4",
 # dev shapes
 "reste 4: {o}({a},{b})", "{a} et {b}: {o} mod4",
 # audit A shapes, not trained or dev
 "reste4 pour {a} {o} {b}?", "{o}? {a}/{b} modulo 4",
 "modulo 4 {a} {o} {b}?", "{o} {a},{b} mod4?",
 # audit B new aliases + shapes
 "r: {a} {o} {b} m4", "m4 {o} de {a} et {b}",
)
# Primary tokenizer and fixed template splits. Separate operand bands (00..15 / 16..23 / 68..79 / 80..91).
def make_data(tok,lo,hi,templates,seed,per_op=144,alias="all"):
    rng=np.random.default_rng(seed); rows=[]
    for op,words in enumerate(ALIASES):
        choices=(words[0],) if alias=="symbol" else (NOVEL[op],) if alias=="novel" else words
        # Unique prompt strings, uniform class counts, deterministic randomized sampling.
        pool=[(a,b,t,w) for a in range(lo,hi) for b in range(lo,hi) for t in templates for w in choices]
        if per_op>len(pool):raise ValueError("not enough examples")
        for idx in rng.choice(len(pool),per_op,replace=False):
            a,b,t,w=pool[int(idx)];prompt=TEMPLATES[t].format(o=w,a=f"{a:02d}",b=f"{b:02d}")
            ids=bpe.encode(prompt,tok)
            if not ids or len(ids)>32:raise ValueError(f"prompt too long: {prompt}")
            rows.append((prompt,ids+[0]*(32-len(ids)),len(ids)-1,base.oracle(op,a,b),op,a,b))
    perm=rng.permutation(len(rows));rows=[rows[i] for i in perm]
    return dict(text=[r[0] for r in rows],x=np.asarray([r[1] for r in rows],np.int64),pos=np.asarray([r[2] for r in rows]),answer=np.asarray([r[3] for r in rows]),op=np.asarray([r[4] for r in rows]),a=np.asarray([r[5] for r in rows]),b=np.asarray([r[6] for r in rows]))
def lex(texts,width=128):
    # Generic word/symbol hashing, no oracle labels or operation dictionary.
    x=np.zeros((len(texts),width),np.float32)
    for i,t in enumerate(texts):
        for w in re.findall(r"[a-z]+|[0-9]+|[+*\-]",t.lower()):
            if w.isdigit():w="#"
            bin=int.from_bytes(hashlib.blake2s(w.encode(),digest_size=4).digest(),"little")%width
            x[i,bin]+=1
    return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1)
def inputs(Q,D,cfg,lexical):
    x=old.features(Q,D,cfg,True)
    # Normalize hidden features per example, avoid magnitudes from different formats dominating.
    x=x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-8)
    return np.concatenate((x,lex(D["text"])),axis=1) if lexical else x
def initial(d,seed):
    rng=np.random.default_rng(seed+333)
    return dict(W=rng.normal(0,.01,(d,6)).astype(np.float32),b=np.zeros(6,np.float32))
def fit(x,y,seed,run,steps,lr):
    H=initial(x.shape[1],seed);rng=np.random.default_rng(seed+800+run)
    m={k:np.zeros_like(v) for k,v in H.items()};v=p.cp(m);trace=[]
    for t in range(1,steps+1):
        ids=rng.integers(len(y),size=64);z=x[ids];loss,g=base.ce(z@H["W"]+H["b"],y[ids])
        G=dict(W=z.T@g,b=g.sum(0));norm=float(np.sqrt(sum(np.sum(q*q) for q in G.values())))
        if not np.isfinite(loss+norm):raise ValueError("nonfinite training")
        for k in H:
            q=G[k]*min(1.0,1.0/max(norm,1e-12));m[k]=.9*m[k]+.1*q;v[k]=.999*v[k]+.001*q*q
            H[k]-=lr*(m[k]/(1-.9**t))/(np.sqrt(v[k]/(1-.999**t))+1e-8)
        trace.append((float(loss),norm))
    return H,trace
def pack(H):
    ans={k:v.astype(np.float16).astype(np.float32) for k,v in H.items()}
    if not all(np.isfinite(v).all() for v in ans.values()):raise ValueError("nonfinite FP16")
    return ans
def spectral(H):
    # SOSC/D2 descriptive diagnostics only (no impossible QR threshold).
    # W can be rectangular; use singular values, not eigenvalue criticality.
    W=np.asarray(H["W"],dtype=np.float64)
    if W.ndim!=2 or not W.size or not np.isfinite(W).all():raise ValueError("invalid spectrum")
    sv=np.linalg.svd(W,compute_uv=False)
    if sv[0]==0:return {"defined":False}
    q=(sv/sv[0])**2;pdim=len(sv)
    sums=float(q.sum()); reff=sums*sums/float(q@q)
    return dict(defined=True,p=pdim,aw=sums/pdim,sc=sums,r_eff=reff,r_eff_norm=reff/pdim)
def average(heads):
    if not heads or any(h.keys()!=heads[0].keys() for h in heads):raise ValueError("incompatible heads")
    a={}
    for k in heads[0]:
        if any(h[k].shape!=heads[0][k].shape or not np.isfinite(h[k]).all() for h in heads):raise ValueError("incompatible heads")
        a[k]=np.mean(np.stack([h[k] for h in heads]),axis=0,dtype=np.float32)
    return a
def probs(x,H):
    z=x@H["W"]+H["b"];z-=z.max(1,keepdims=True);q=np.exp(z);return q/q.sum(1,keepdims=True)
def score(x,D,H,threshold=0.):
    q=probs(x,H);pred=q.argmax(1);conf=q.max(1);mask=conf>=threshold;err=pred!=D["op"]
    routed=np.array([base.oracle(int(o),int(a),int(b)) for o,a,b in zip(pred,D["a"],D["b"])])
    return dict(rows=len(pred),route_accuracy=float((~err).mean()),oracle_operands_accuracy=float((routed==D["answer"]).mean()),threshold=float(threshold),accepted=int(mask.sum()),coverage=float(mask.mean()),accepted_accuracy=float((~err[mask]).mean()) if mask.any() else None,nll=float(-np.log(np.maximum(q[np.arange(len(q)),D["op"]],1e-30)).mean()))
def calibrate(x,D,H):
    # Empirical dev criterion only; no risk guarantee under distribution shift.
    for t in (0.,.30,.40,.50,.60,.70,.80,.90,.95,.98,.99):
        r=score(x,D,H,t)
        if r["accepted"]>=64 and r["accepted_accuracy"]>=.98:return t
    return 1.01
def soup(heads,x,D):
    # Same frozen backbone and exact common initialization; greedy score on dev, FP16.
    rank=sorted(range(len(heads)),key=lambda i:(-score(x,D,pack(heads[i]))["route_accuracy"],score(x,D,pack(heads[i]))["nll"],i))
    selected=[rank[0]];current=score(x,D,pack(heads[rank[0]]))
    for i in rank[1:]:
        candidate=score(x,D,pack(average([heads[k] for k in selected+[i]])))
        if (candidate["route_accuracy"],-candidate["nll"])>=(current["route_accuracy"],-current["nll"]):
            selected.append(i);current=candidate
    return rank[0],selected,average([heads[i] for i in selected])
def protocol_library(path):
    here=Path(__file__).parent
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror","-O2","-shared","-fPIC",str(here/"p4_algo_protocol.c"),str(here/"p4_algo.c"),"-o",str(path)],check=True)
    lib=ctypes.CDLL(str(path));lib.p4_algo_parse.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_uint),ctypes.POINTER(ctypes.c_int),ctypes.POINTER(ctypes.c_int)];lib.p4_algo_parse.restype=ctypes.c_int
    lib.p4_algo_execute.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_int)];lib.p4_algo_execute.restype=ctypes.c_int
    return lib
def strict_parse(lib,text):
    b=text.encode() if isinstance(text,str) else text;op=ctypes.c_uint(999);a=ctypes.c_int(-1);c=ctypes.c_int(-1);out=ctypes.c_int(-99)
    r=lib.p4_algo_parse(b,len(b),ctypes.byref(op),ctypes.byref(a),ctypes.byref(c))
    ex=lib.p4_algo_execute(b,len(b),ctypes.byref(out))
    if r:
        assert ex!=0 and (op.value,a.value,c.value,out.value)==(999,-1,-1,-99)
        return None
    assert ex==0
    return op.value,a.value,c.value,out.value
def parser_score(lib,D):
    accepted=correct=wrong=0
    for t,o,a,b,y in zip(D["text"],D["op"],D["a"],D["b"],D["answer"]):
        r=strict_parse(lib,t)
        if r is not None:
            accepted+=1
            if r==(o,a,b,y):correct+=1
            else:wrong+=1
    return dict(rows=len(D["text"]),accepted=accepted,correct=correct,wrong=wrong,coverage=accepted/len(D["text"]),accuracy_conditional=correct/accepted if accepted else None)
def run(out,seeds,steps):
    seq,dev,audit,mid,digest,tok=s.fresh_data(True);cfg=(32,64,2,4)
    T=make_data(tok,0,16,(0,1),101,144,"symbol")
    V=make_data(tok,0,16,range(8),102,288)
    D=make_data(tok,16,24,(8,9),103,128)
    A=make_data(tok,68,80,(10,11,12,13),104,216)
    B=make_data(tok,80,92,(14,15),105,216,"novel")
    # Same templates dev split for selection + new syntax validation. No training on audit.
    groups=[T,V,D,A,B]
    assert all(not set(groups[i]["text"])&set(groups[k]["text"]) for i in range(len(groups)) for k in range(i+1,len(groups)) if (i,k)!=(0,1))
    with tempfile.TemporaryDirectory() as tmp:
        lib=protocol_library(Path(tmp)/"tool.so");parser={name:parser_score(lib,z) for name,z in (("dev",D),("audit_A",A),("audit_B",B))}
    rows=[];ret=[]
    for seed in seeds:
        ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
        P,Y,W,_,_=p.fit(ref,ref,pred,seq,cfg,mid,seed,"shared",48,reg=.15,regularizer=s.floor60)
        for bits in (2,3):
            parent,_,w,_,_=p.fit(P,Y,W,seq,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=s.floor60)
            Q=p.mixed.quantize(parent,p.qprofile(parent,bits));snapshot=p.cp(Q);before=p.cp(parent);wp=p.cp(w)
            d0=base.retention(parent,ref,w,dev,cfg,mid,bits,12345);b0=base.retention(ref,ref,pred,dev,cfg,mid,bits,12345)
            xt=inputs(Q,T,cfg,False);xv=inputs(Q,V,cfg,False);xd=inputs(Q,D,cfg,False)
            xvl=np.concatenate((xv,lex(V["text"])),1);xdl=np.concatenate((xd,lex(D["text"])),1)
            candidates=[]
            for name,x,ds,runid,lr in (("old_route",xt,T,0,.02),("diverse_route",xv,V,0,.02)):
                h,trace=fit(x,ds["op"],seed,runid,steps,lr);candidates.append((name,h,False,trace))
            heads=[];traces=[]
            for runid,lr in enumerate((.015,.025,.04)):
                h,trace=fit(xvl,V["op"],seed,runid,steps,lr);heads.append(h);traces.append(trace);candidates.append((f"lexical_{runid}",h,True,trace))
            best,selected,greedy=soup(heads,xdl,D)
            candidates.extend((("lexical_best",heads[best],True,[]),("soup_uniform",average(heads),True,[]),("soup_greedy",greedy,True,[])))
            d1=base.retention(parent,ref,w,dev,cfg,mid,bits,12345)
            unchanged=all(np.array_equal(before[k],parent[k]) for k in parent) and all(np.array_equal(snapshot[k],Q[k]) for k in Q) and all(np.array_equal(wp[k],w[k]) for k in w)
            assert unchanged
            gate=base.guarded(d1,d0,p.gate(d1,b0))
            for name,h,lexical,trace in candidates:
                h=pack(h);dx=xdl if lexical else xd;t=calibrate(dx,D,h)
                row=dict(seed=seed,bits=bits,method=name,dev=score(dx,D,h,t),gate=gate,unchanged=unchanged,payload=sum(v.size*2 for v in h.values()),spectrum=spectral(h),trace=trace,selected=selected if name=="soup_greedy" else [best] if name=="lexical_best" else None)
                rows.append(row);ret.append((Q,h,lexical,t))
                print(json.dumps({k:v for k,v in row.items() if k!="trace"},allow_nan=False),flush=True)
    # Freeze all decisions before audit. Share cached encoder features per parent.
    cache={}
    for row,(Q,h,lexical,t) in zip(rows,ret):
        key=(row["seed"],row["bits"])
        if key not in cache:cache[key]=(inputs(Q,A,cfg,False),inputs(Q,B,cfg,False))
        x,y=cache[key]
        if lexical:x=np.concatenate((x,lex(A["text"])),1);y=np.concatenate((y,lex(B["text"])),1)
        row["audit_A"]=score(x,A,h,t);row["audit_B"]=score(y,B,h,t)
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,seed_list=seeds,steps=steps,rows=rows,parser=parser,splits={"old":"0..15 templates 0/1 symbol","train":"0..15 templates 0..7 aliases","dev":"16..23 templates 8/9 aliases","audit_A":"68..79 templates 10..13 seen aliases","audit_B":"80..91 templates 14/15 novel aliases"},note="Strict parser actual end-to-end typed execution; neural answer uses oracle operands, no execution. All weights unchanged except route head; dev empirical calibration only."),allow_nan=False,separators=(",",":"))+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--seeds",type=int,nargs="+",default=[42,43,44]);a.add_argument("--steps",type=int,default=256);v=a.parse_args()
    if not 1<=v.steps<=512 or not 1<=len(v.seeds)<=5 or len(set(v.seeds))!=len(v.seeds):a.error("bounded")
    run(v.out,v.seeds,v.steps)
