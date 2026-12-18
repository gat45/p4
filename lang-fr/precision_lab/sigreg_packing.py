"""Bit-exact C decoder check on locally retrained candidate. No weights saved.
FP16 vectors and predictor are rounded then evaluated with NumPy forward.
No claim of C full inference or hardware performance.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import argparse,ctypes,hashlib,json,subprocess,tempfile
from pathlib import Path
import numpy as np
import jepa_encoder as j,quant_transformer as legacy
from . import pmax_lab as p,sigreg_lab as s

def build(path):
    so=Path(path)/"g32.so";src=Path(__file__).with_name("g32_decode.c")
    subprocess.run(["cc","-Wall","-Wextra","-Werror","-O2","-shared","-fPIC",str(src),"-lm","-o",str(so)],check=True)
    lib=ctypes.CDLL(str(so));f=lib.p4_g32_decode
    f.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t];f.restype=ctypes.c_int
    return lib
def decode(lib,codes,scales,bits,count):
    codes=np.ascontiguousarray(codes,dtype=np.uint8);scales=np.ascontiguousarray(scales,dtype=np.uint16)
    out=np.empty(count,np.float32)
    rc=lib.p4_g32_decode(codes.ctypes.data,codes.size,scales.ctypes.data,scales.size,bits,count,out.ctypes.data,out.size)
    if rc!=0:raise ValueError(f"invalid packed matrix rc={rc}")
    return out
def roundtrip(P,W,bits,lib):
    Q={};h=hashlib.sha256();payload=0;n=0;maxerr=0.
    for k in sorted(P):
        if k=="ema_decay":continue
        w=P[k];h.update(k.encode()+b"\x00")
        if w.ndim==2:
            dq,code,sc=p.mixed.quant_group(w,bits,32)
            blob=legacy.pack(code,bits,2**(bits-1)-1);half=sc.view(np.uint16)
            out=decode(lib,blob,half,bits,w.size).reshape(w.shape)
            err=float(np.max(abs(dq-out)));maxerr=max(maxerr,err)
            if not np.array_equal(dq,out):raise RuntimeError("C decoder mismatch")
            n+=w.size;payload+=blob.nbytes+half.nbytes
            h.update(blob.tobytes());h.update(half.astype("<u2").tobytes());Q[k]=out
        else:
            half=w.astype("<f2");payload+=half.nbytes;Q[k]=half.astype(np.float32);h.update(half.tobytes())
    pred={k:v.astype("<f2").astype(np.float32) for k,v in W.items()}
    pb=sum(v.size*2 for v in pred.values())
    for k,v in sorted(pred.items()):h.update(k.encode()+b"\x00");h.update(v.astype("<f2").tobytes())
    return Q,pred,dict(encoder_payload=payload,predictor_payload=pb,packed_scalars_checked=n,max_c_decode_error=maxerr,combined_sha256=h.hexdigest())
def run(out):
    train,dev,audit,mid,digest,tok=s.fresh_data(True);cfg=(32,64,2,4);rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        lib=build(tmp)
        # Negative cases and multibyte boundaries; 7th/3rd reserved code.
        for bits in (2,3):
            limit=2**(bits-1)-1;codes=np.full(39,limit,dtype=np.int8);blob=legacy.pack(codes,bits,limit);sc=np.array([.5,.25],np.float16).view(np.uint16)
            assert np.array_equal(decode(lib,blob,sc,bits,39),np.r_[np.full(32,.5*limit),np.full(7,.25*limit)].astype(np.float32))
            try:decode(lib,np.full_like(blob,255),sc,bits,39);raise AssertionError("reserved accepted")
            except ValueError:pass
            try:decode(lib,blob[:-1],sc,bits,39);raise AssertionError("trunc accepted")
            except ValueError:pass
        for seed in (42,43,44,45,46):
            ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
            P,Y,W,_,_=p.fit(ref,ref,pred,train,cfg,mid,seed,"shared",48,reg=.15,regularizer=s.floor60)
            for bits in (2,3):
                pp,_,ww,_,_=p.fit(P,Y,W,train,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=s.floor60)
                qb,wb,_=roundtrip(ref,pred,bits,lib);q,w,receipt=roundtrip(pp,ww,bits,lib)
                def assess(Q,W,X,mask_seed):return {"native":p.evaluate(Q,Q,W,X,cfg,mid,mask_seed),"fixed":p.evaluate(Q,ref,W,X,cfg,mid,mask_seed)}
                a=assess(q,w,dev,12345);b=assess(qb,wb,dev,12345)
                row=dict(seed=seed,bits=bits,receipt=receipt,gate=s.gate_detail(a,b),dev=a,audit=assess(q,w,audit,54321));rows.append(row);print(row,flush=True)
    Path(out).write_text(json.dumps(dict(corpus_sha256=digest,method="vicreg_floor60",rows=rows,note="C decoder only; FP16 vectors/predictor; NumPy forward; same extension audit reused, no weights published"),indent=2,allow_nan=False)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);run(a.parse_args().out)
