"""Requantize the checked-in trained Q8 Transformer (NOT original FP32).
Row scales, real ternary/3/4-bit bitstreams. Normalization/bias stay Q8.
Compare same held-out split; reproduce tokenizer and check reference prompt.
No hardware performance claim. Generated headers are not checked in.
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, ctypes as C, subprocess, tempfile
from pathlib import Path
import numpy as np
import bpe, corpus_full as cf, transformer as tr

ROOT=Path(__file__).resolve().parent
FW=ROOT.parent/"firmware/orbe-llm/main"
HEADER=FW/"transformer_q8.h"
VECTORS=FW/"transformer_vectors.h"
MATS={"WTE":"wte","WPE":"wpe","WQ":"Wq","WK":"Wk","WV":"Wv","WO":"Wo","W1":"W1","W2":"W2"}
VEC={"LN1G":"ln1g","LN1B":"ln1b","LN2G":"ln2g","LN2B":"ln2b","B1":"b1","B2":"b2","LNFG":"lnfg","LNFB":"lnfb"}

def read_header(path=HEADER):
    s=path.read_text()
    dims={k:int(re.search(r"#define TR_"+k+r" (\d+)",s)[1]) for k in ("VOCAB","T","D","L","H","F")}
    arrays={}
    for typ,name,count,body in re.findall(r"static const (int8_t|float) (TR_\w+)\[(\d+)\] = \{(.*?)\};",s,re.S):
        a=np.fromstring(body.replace("f","").strip().rstrip(","),sep=",",dtype=np.int8 if typ=="int8_t" else np.float32)
        assert len(a)==int(count),name
        arrays[name]=a
    for name,value in re.findall(r"static const float (TR_\w+) = ([^;]+);",s):
        arrays[name]=np.float32(value.rstrip("f"))
    P={}; matrices={}
    for base,key in {**MATS,**VEC}.items():
        names=[(f"TR_{base}",key)] if base in ("WTE","WPE","LNFG","LNFB") else [(f"TR_{base}_{l}",f"{key}_{l}") for l in range(dims["L"])]
        for name,k in names:
            q,sc=arrays[name],arrays[name+"_SCALE"]
            if base in MATS:
                q=q.reshape(len(sc),-1)
                P[k]=q.astype(np.float32)*sc[:,None];matrices[name]=(k,P[k],q,sc)
            else:P[k]=q.astype(np.float32)*sc
    bytes_q8=sum(v.nbytes for v in arrays.values())
    return s,dims,P,matrices,bytes_q8

def quant_rows(w,limit):
    """Deterministic scale search on weights only, no evaluation data."""
    ma=np.maximum(np.max(np.abs(w),axis=1),1e-12)
    loss=np.full(len(w),np.inf); q0=np.zeros_like(w,dtype=np.int8);scale=np.ones(len(w),np.float32)
    for f in np.linspace(.20,1.,33,dtype=np.float32):
        sc=ma*f/limit
        q=np.clip(np.rint(w/sc[:,None]),-limit,limit).astype(np.int8)
        err=np.mean((w-q*sc[:,None])**2,axis=1)
        good=err<loss;loss[good]=err[good];q0[good]=q[good];scale[good]=sc[good]
    return q0,scale

def pack(q,bits,offset):
    codes=(q.ravel().astype(np.int16)+offset).astype(np.uint8)
    assert np.all(codes < (1<<bits))
    # packbits is little-endian across each code, including byte crossings.
    out=np.packbits(((codes[:,None]>>np.arange(bits,dtype=np.uint8))&1).ravel(),bitorder="little")
    decoded=np.unpackbits(out,bitorder="little")[:len(codes)*bits].reshape(-1,bits) @ (1<<np.arange(bits))
    assert np.array_equal(decoded.astype(np.int16)-offset,q.ravel())
    return out

def replace_array(src,name,values,ctype):
    values=np.asarray(values).ravel()
    step=24 if ctype=="uint8_t" else 6
    convert=(lambda x:str(int(x))) if ctype=="uint8_t" else (lambda x:format(float(x),".9e")+"f")
    block=f"static const {ctype} {name}[{len(values)}] = {{\n"+''.join("  "+",".join(map(convert,values[i:i+step]))+",\n" for i in range(0,len(values),step))+"};"
    src,n=re.subn(r"static const (?:int8_t|float) "+name+r"\[\d+\] = \{.*?\};",lambda _:block,src,flags=re.S)
    assert n==1,name
    return src

def make_variant(src,P,matrices,size,bits,offset,out):
    dst=dict(P);total=size
    for name,(k,w,old,oldsc) in matrices.items():
        q,sc=quant_rows(w,offset)
        packed=pack(q,bits,offset)
        dst[k]=q.astype(np.float32)*sc[:,None]
        src=replace_array(src,name,packed,"uint8_t")
        src=replace_array(src,name+"_SCALE",sc,"float")
        total+=packed.nbytes+sc.nbytes-old.nbytes-oldsc.nbytes
    src=src.replace("#include <stdint.h>",f"#include <stdint.h>\n#define TR_PACK_BITS {bits}\n#define TR_PACK_OFFSET {offset}",1)
    out.write_text(src)
    return dst,total

def logp(z):
    z=z.astype(np.float64);z-=z.max(axis=-1,keepdims=True)
    return z-np.log(np.exp(z).sum(axis=-1,keepdims=True))

def run_c(header,params,dims,seqs,out):
    host=ROOT/"tests/host"
    lib=out/"runtime.so"
    cmd=["cc","-O2","-std=c11","-Wall","-Wextra","-Werror","-fPIC","-shared",f"-I{host/'stub'}",f"-I{FW}"]
    if header:cmd+=[f'-DTR_QUANT_HEADER="{header.resolve()}"']
    subprocess.run(cmd+[str(host/"heap_stub.c"),str(FW/"transformer_step.c"),"-lm","-o",str(lib)],check=True)
    dll=C.CDLL(str(lib.resolve()));dll.transformer_logits.restype=C.POINTER(C.c_float)
    dll.transformer_step.argtypes=[C.c_int];dll.transformer_state_bytes.restype=C.c_size_t
    V,T,d,L,H,F=(dims[x] for x in ("VOCAB","T","D","L","H","F"))
    assert dll.transformer_init()==0
    mx=0.;match=num=0
    for seq in seqs:
        dll.transformer_reset()
        ref=tr.forward(params,np.asarray([seq],np.int64),T,d,L,H,F)[0]
        for i,tok in enumerate(seq):
            assert dll.transformer_step(int(tok))==0
            actual=np.ctypeslib.as_array(dll.transformer_logits(),shape=(V,))
            assert np.isfinite(actual).all()
            mx=max(mx,float(np.max(abs(actual-ref[i]))))
            match+=int(actual.argmax()==ref[i].argmax());num+=1
    dll.transformer_deinit()
    assert mx<.05 and match==num,(mx,match,num)
    return dict(c_parity=match,c_tokens=num,max_logit_error=mx,state_bytes=dll.transformer_state_bytes())

def evaluate(out,limit_windows=0):
    out.mkdir(parents=True,exist_ok=True)
    src,dim,P,matrices,q8bytes=read_header()
    V,T,d,L,H,F=(dim[x] for x in ("VOCAB","T","D","L","H","F"))
    stories,digest=cf.load_full();train,test=cf.split_full(stories)
    tok=bpe.train_bpe(train,V)
    prompt=bpe.encode("Le petit chat",tok)
    vec=[int(t) for t in re.search(r"TR_TEST_INPUT\[\d+\] = \{(.*?)\};",VECTORS.read_text(),re.S)[1].split(",") if t.strip()]
    assert len(prompt)>0 and prompt==vec[:len(prompt)] and tok["vocab_size"]==V
    stream=[]
    for story in test:stream.extend(bpe.encode(story,tok));stream.extend(bpe.encode("\n\n",tok))
    ch=tr.make_chunks(np.asarray(stream,np.int64),T)
    if limit_windows:ch=ch[:limit_windows]
    assert len(ch)>0
    ids,targets=ch[:,:-1],ch[:,1:]
    names=[("Q8",8,127),("ternary",2,1),("INT3",3,3),("INT4",4,7)]
    variants={};headers={};sizes={}
    for name,bits,off in names:
        if bits==8:variants[name]=P;headers[name]=None;sizes[name]=q8bytes
        else:
            header=out/f"{name}.h";variants[name],sizes[name]=make_variant(src,P,matrices,q8bytes,bits,off,header);headers[name]=header
    counts={n:dict(nll=0.,correct=0,kl=0.,agreement=0) for n,_,_ in names}
    num=0;bytecount=0
    for i in range(0,len(ids),8):
        x=ids[i:i+8];y=targets[i:i+8].ravel()
        ref=logp(tr.forward(P,x,T,d,L,H,F).reshape(-1,V)); rp=np.exp(ref)
        num+=len(y)
        bytecount+=sum(len(tok["expansions"][str(int(j))]) for j in y)
        for name,_,_ in names:
            z=ref if name=="Q8" else logp(tr.forward(variants[name],x,T,d,L,H,F).reshape(-1,V))
            a=counts[name];a["nll"]-=float(z[np.arange(len(y)),y].sum());a["correct"]+=int((z.argmax(-1)==y).sum())
            a["kl"]+=float(np.sum(rp*(ref-z)));a["agreement"]+=int((z.argmax(-1)==ref.argmax(-1)).sum())
    results={}
    for name,bits,off in names:
        a=counts[name];v=sizes[name];sub=out/name;sub.mkdir(exist_ok=True)
        results[name]=dict(bits=bits,bytes=v,params=sum(w.size for w in P.values()),bits_per_param=8*v/sum(w.size for w in P.values()),saving_pct=100*(1-v/q8bytes),ppl=math.exp(a["nll"]/num),bits_per_token=a["nll"]/num/math.log(2),bits_per_byte=a["nll"]/bytecount/math.log(2),top1=a["correct"]/num,kl_vs_q8=a["kl"]/num,agreement=a["agreement"]/num,**run_c(headers[name],variants[name],dim,[vec,list(ids[0]),list(ids[-1])],sub))
    result=dict(header_sha256=hashlib.sha256(HEADER.read_bytes()).hexdigest(),corpus_sha256=digest,tokenizer_sha256=hashlib.sha256(json.dumps(tok,sort_keys=True).encode()).hexdigest(),tokenizer_prompt=prompt,tokenizer_reconstructed=True,tokenizer_identity_limit="exact prompt and reported corpus protocol; original tokenizer checkpoint absent",sequences=len(ch),tokens=num,bytes_evaluated=bytecount,config=dim,source="trained exported Q8; requantization, not FP32/QAT",variants=results)
    (out/"results.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps(result,indent=2))
    return result

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,required=True);ap.add_argument("--limit-windows",type=int,default=0);args=ap.parse_args();evaluate(args.out,args.limit_windows)
