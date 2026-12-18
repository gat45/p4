"""End-to-end C packed encoder + predictor, actual local QAT candidates.
Weights stay in memory, no firmware or bus claims. CPU/stack/workspace benchmark.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,ctypes as C,json,platform,statistics,subprocess,tempfile,time
from pathlib import Path
import numpy as np
import jepa_encoder as j,quant_transformer as legacy
from . import pmax_lab as p,sigreg_lab as s

class Tensor(C.Structure):
    _fields_=[("codes",C.c_void_p),("code_bytes",C.c_size_t),("half",C.c_void_p),("half_count",C.c_size_t),("rows",C.c_uint),("cols",C.c_uint),("bits",C.c_uint)]
class Model(C.Structure):
    _fields_=[("vocab",C.c_uint),("max_tokens",C.c_uint),("d",C.c_uint),("layers",C.c_uint),("heads",C.c_uint),("tensors",C.POINTER(Tensor)),("tensor_count",C.c_size_t)]
MP=C.POINTER(Model);ptr=C.c_void_p;size=C.c_size_t
def build(tmp):
    src=Path(__file__).with_name("p4_encoder_runtime.c").resolve();obj=Path(tmp)/"enc.o";so=Path(tmp)/"enc.so"
    subprocess.run(["cc","-std=c99","-Wall","-Wextra","-Werror","-O3","-fPIC","-fstack-usage","-c",str(src),"-o",str(obj)],check=True)
    subprocess.run(["cc","-shared",str(obj),"-lm","-o",str(so)],check=True)
    lib=C.CDLL(str(so))
    for name,args,rt in [
        ("p4_enc_validate",[MP],C.c_int),("p4_enc_workspace",[MP,size],size),("p4_enc_split_workspace",[MP,size],size),
        ("p4_enc_forward",[MP,ptr,size,ptr,size,ptr,size],C.c_int),("p4_enc_predict",[MP,ptr,size,size,ptr,size],C.c_int),
        ("p4_enc_embed",[MP,ptr,size,ptr,size],C.c_int),("p4_enc_layer",[MP,C.c_uint,ptr,size,size,ptr,size],C.c_int),("p4_enc_final",[MP,ptr,size,size],C.c_int)]:
        f=getattr(lib,name);f.argtypes=args;f.restype=rt
    return lib,(Path(tmp)/"enc.su").read_text()
def keys(L):
    out=["wte","wpe"]
    for l in range(L):
        out.extend(f"{k}_{l}" for k in ("ln1g","ln1b","Wq","Wk","Wv","Wo","ln2g","ln2b","W1","b1","W2","b2"))
    return out+["lnfg","lnfb","predictor_W","predictor_b"]
def address(a):return a.ctypes.data
class Packed:
    def __init__(self,P,W,bits,cfg,lib):
        self.lib=lib;T,d,L,H=cfg;self.arr=[];self.ref={};self.pred={};self.payloads=[];ts=[]
        for k in keys(L):
            v=(W[k.removeprefix("predictor_")] if k.startswith("predictor_") else P[k])
            rows,cols=(v.shape if v.ndim==2 else (1,v.size))
            if v.ndim==2 and not k.startswith("predictor_"):
                dq,code,sc=p.mixed.quant_group(v,bits,32)
                b=legacy.pack(code,bits,2**(bits-1)-1);h=sc.view(np.uint16);ts.append(Tensor(address(b),b.size,address(h),h.size,rows,cols,bits))
                self.ref[k]=dq;self.arr.extend([b,h]);self.payloads.append(b.nbytes+h.nbytes)
            else:
                h=np.ascontiguousarray(v.astype(np.float16).view(np.uint16));ts.append(Tensor(None,0,address(h),h.size,rows,cols,0))
                ref=h.view(np.float16).astype(np.float32).reshape(v.shape)
                if k.startswith("predictor_"):self.pred[k.removeprefix("predictor_")]=ref
                else:self.ref[k]=ref
                self.arr.append(h);self.payloads.append(h.nbytes)
        self.ts=(Tensor*len(ts))(*ts);self.m=Model(P["wte"].shape[0],T,d,L,H,self.ts,len(ts));self.d=d
        if lib.p4_enc_validate(C.byref(self.m)):raise ValueError("model invalid")
    def reduced(self,indices):
        # A partial model descriptor with only stage-owned weights. Callers must
        # use the corresponding stage API, not full forward.
        ts=(Tensor*len(self.ts))(*(self.ts[i] if i in indices else Tensor() for i in range(len(self.ts))))
        m=Model(self.m.vocab,self.m.max_tokens,self.m.d,self.m.layers,self.m.heads,ts,len(ts))
        return m,ts
    def forward(self,ids,split=False):
        ids=np.asarray(ids)
        if ids.ndim!=1 or not 1<=len(ids)<=self.m.max_tokens or not np.issubdtype(ids.dtype,np.integer) or np.any(ids<0) or np.any(ids>=self.m.vocab):raise ValueError("invalid input ids")
        a=np.ascontiguousarray(ids,dtype=np.uint16);n=len(a);out=np.empty((n,self.d),np.float32);lib=self.lib;m=C.byref(self.m)
        if not split:
            scratch=np.empty(lib.p4_enc_workspace(m,n),np.float32)
            rc=lib.p4_enc_forward(m,address(a),n,address(out),out.size,address(scratch),scratch.size)
        else:
            e,et=self.reduced({0,1})
            rc=lib.p4_enc_embed(C.byref(e),address(a),n,address(out),out.size)
            scratch=np.empty(lib.p4_enc_split_workspace(m,n),np.float32)
            for l in range(self.m.layers):
                if rc:break
                layer,lt=self.reduced(set(range(2+12*l,2+12*(l+1))))
                rc=lib.p4_enc_layer(C.byref(layer),l,address(out),n,out.size,address(scratch),scratch.size)
            if not rc:
                z,zt=self.reduced({2+12*self.m.layers,3+12*self.m.layers})
                rc=lib.p4_enc_final(C.byref(z),address(out),n,out.size)
        if rc:raise ValueError(f"C encode {rc}")
        return out
    def predict(self,x):
        x=np.ascontiguousarray(x,dtype=np.float32);out=np.empty_like(x);n=x.shape[0]
        if x.ndim!=2 or x.shape[1]!=self.d:raise ValueError("invalid prediction shape")
        z,zt=self.reduced({4+12*self.m.layers,5+12*self.m.layers})
        rc=self.lib.p4_enc_predict(C.byref(z),address(x),n,x.size,address(out),out.size)
        if rc:raise ValueError(f"C predict {rc}")
        return out
    def c_batch(self,X):return np.stack([self.forward(x) for x in X])
def metrics(ids,mask,h,y,pred):
    pos=np.where(mask,np.arange(ids.shape[1]),-1).max(1);a=[]
    for i,at in enumerate(pos):
        cand=y[:,at];q=pred[i,at];sim=(cand@q)/np.maximum(np.linalg.norm(cand,axis=1)*np.linalg.norm(q),1e-8)
        same=np.all(ids[:,:at+1]==ids[i,:at+1],axis=1);same[i]=False;sim[same]=-np.inf
        a.append((float(sim[i]),float(np.max(np.delete(sim,i))),int(np.argmax(sim)==i)))
    a=np.asarray(a);xs=p.stat(h[mask]);ys=p.stat(y[mask])
    return dict(mse=float(np.mean((pred[mask]-y[mask])**2)),context_std=xs["std"],context_rank=xs["rank"],target_std=ys["std"],target_rank=ys["rank"],retrieval=float(a[:,2].mean()),margin=float((a[:,0]-a[:,1]).mean()),queries=len(ids))
def assess(pack,ref,X,cfg,mid,seed):
    ctx,mask=j.masked_block(X,mid,.3,seed)
    h=pack.c_batch(ctx);y=pack.c_batch(X);pr=np.stack([pack.predict(z) for z in h])
    hn=j.encode(pack.ref,ctx,*cfg);yn=j.encode(pack.ref,X,*cfg);pn=hn@pack.pred["W"]+pack.pred["b"]
    err=dict(context_max_abs=float(np.max(abs(h-hn))),target_max_abs=float(np.max(abs(y-yn))),predictor_max_abs=float(np.max(abs(pr-pn))))
    if max(err.values())>2e-4:raise RuntimeError(f"C parity failed: {err}")
    return dict(native=metrics(X,mask,h,y,pr),fixed=metrics(X,mask,h,j.encode(ref,X,*cfg),pr),parity=err)
def timing(pack,ids):
    n=len(ids);samples=[];split=[];out=pack.forward(ids);other=pack.forward(ids,split=True)
    if not np.array_equal(out,other):raise RuntimeError("offline split discrepancy")
    for _ in range(15):
        t=time.perf_counter_ns();pack.forward(ids);samples.append((time.perf_counter_ns()-t)/1e6)
        t=time.perf_counter_ns();pack.forward(ids,split=True);split.append((time.perf_counter_ns()-t)/1e6)
    return dict(full_ms_median=statistics.median(samples),full_ms_min=min(samples),split_ms_median=statistics.median(split),split_max_abs=float(np.max(abs(out-other))),full_workspace_bytes=4*pack.lib.p4_enc_workspace(C.byref(pack.m),n),split_workspace_bytes=4*pack.lib.p4_enc_split_workspace(C.byref(pack.m),n),activation_buffer_bytes=4*n*pack.d,input_bytes=2*n,descriptor_host_bytes=C.sizeof(Model)+C.sizeof(pack.ts),payload_encoder=sum(pack.payloads[:-2]),payload_predictor=sum(pack.payloads[-2:]),n=n)
def run(out,seeds):
    train,dev,audit,mid,digest,_=s.fresh_data(True);cfg=(32,64,2,4);rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        lib,stack=build(tmp)
        for seed in seeds:
            ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
            P,Y,W,_,_=p.fit(ref,ref,pred,train,cfg,mid,seed,"shared",48,reg=.15,regularizer=s.floor60)
            for bits in (2,3):
                pp,_,ww,_,_=p.fit(P,Y,W,train,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=s.floor60)
                base=Packed(ref,pred,bits,cfg,lib);pack=Packed(pp,ww,bits,cfg,lib)
                db=assess(base,ref,dev,cfg,mid,12345);da=assess(pack,ref,dev,cfg,mid,12345);aa=assess(pack,ref,audit,cfg,mid,54321)
                t=timing(pack,audit[0])
                # stage-owned payload, host simulated transfer of embedding/layer output
                lbytes=[sum(pack.payloads[2+12*l:2+12*(l+1)]) for l in range(cfg[2])]
                row=dict(seed=seed,bits=bits,dev=da,audit=aa,gate=s.gate_detail(da,db),timing=t,layer_payload=lbytes)
                rows.append(row);print(json.dumps(row,allow_nan=False),flush=True)
                Path(out).with_suffix(".progress.json").write_text(json.dumps(rows,allow_nan=False)+"\n")
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,seed_list=seeds,cfg=cfg,rows=rows,compiler_stack_usage=stack,host=platform.platform(),cpu=platform.processor(),note="host x86 C runtime; caller allocation, no MCU or actual bus; reused extension audit only",tolerance=2e-4),indent=2,allow_nan=False)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);a.add_argument("--seeds",type=int,nargs="+",default=[42,43,44,45,46]);v=a.parse_args()
    if not 1<=len(v.seeds)<=5 or len(set(v.seeds))!=len(v.seeds):a.error("bounded unique seeds")
    run(v.out,v.seeds)
