"""Portable mixed low-bit weights with binary16 group scales (host first).
Only matrices quantized; the checked-in Q8 vectors remain fixed.
"""
from pathlib import Path
import math,re
import numpy as np
import quant_transformer as legacy

def quant_group(w,bits,group,steps=9):
    if bits not in (2,3,4) or group<=0 or steps<2:
        raise ValueError("invalid format")
    limit=2**(bits-1)-1
    flat=np.asarray(w,np.float32).reshape(-1)
    if not flat.size or not np.isfinite(flat).all():raise ValueError("nonfinite weights")
    groups=np.pad(flat,(0,(-len(flat))%group)).reshape(-1,group)
    ma=np.maximum(np.max(abs(groups),axis=1),1e-7)
    loss=np.full(len(groups),np.inf); q0=np.zeros_like(groups,dtype=np.int8); sc0=np.ones(len(groups),np.float16)
    for f in np.linspace(.25,1,steps,dtype=np.float32):
        sc=np.maximum(ma*f/limit,np.finfo(np.float16).smallest_subnormal).astype(np.float16)
        if not np.isfinite(sc).all():raise ValueError("scale overflow")
        sf=sc.astype(np.float32)
        q=np.clip(np.rint(groups/sf[:,None]),-limit,limit).astype(np.int8)
        err=np.mean((groups-q*sf[:,None])**2,axis=1)
        good=err<loss;loss[good]=err[good];q0[good]=q[good];sc0[good]=sc[good]
    dq=(q0*sc0.astype(np.float32)[:,None]).ravel()[:len(flat)].reshape(w.shape)
    return dq,q0.ravel()[:len(flat)],sc0

def payload(P,profile,vector_bytes):
    return int(vector_bytes+sum((P[k].size*b+7)//8+2*math.ceil(P[k].size/g) for k,(b,g) in profile.items()))

def quantize(P,profile,steps=9):
    return {k:quant_group(w,*profile[k],steps=steps)[0] if k in profile else w.copy() for k,w in P.items()}

def replace_u16(src,name,values):
    a=values.astype(np.float16).view(np.uint16)
    block=f"static const uint16_t {name}[{len(a)}] = {{\n"+''.join("  "+",".join(map(str,a[i:i+16]))+",\n" for i in range(0,len(a),16))+"};"
    src,n=re.subn(r"static const float "+name+r"\[\d+\] = \{.*?\};",lambda _:block,src,flags=re.S)
    assert n==1,name
    return src

def export(P,profile,source,matrices,vector_bytes,path,steps=9):
    src=source;dst={}
    for name,(k,_,_,_) in matrices.items():
        b,g=profile[k]
        dq,q,sc=quant_group(P[k],b,g,steps)
        p=legacy.pack(q,b,2**(b-1)-1)
        src=legacy.replace_array(src,name,p,"uint8_t")
        src=replace_u16(src,name+"_SCALE",sc)
        src=src.replace("#include <stdint.h>",f"#include <stdint.h>\n#define {name}_BITS {b}\n#define {name}_GROUP {g}",1)
        dst[k]=dq
    for k in P:
        if k not in dst:dst[k]=P[k].copy()
    src=src.replace("#include <stdint.h>","#include <stdint.h>\n#define TR_MIXED_LAYOUT 1",1)
    Path(path).write_text(src)
    return dst,payload(P,profile,vector_bytes)
