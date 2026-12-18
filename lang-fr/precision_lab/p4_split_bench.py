"""Simulate offline layer partition P4/C6, FP16 activation link.
No real transport; stage-owned tensors tested by absent descriptors.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import argparse,ctypes as C,json,statistics,tempfile,time
from pathlib import Path
import numpy as np
import jepa_encoder as j
from . import p4_encoder_bench as b,pmax_lab as p,sigreg_lab as s

class Wire(b.Packed):
    def forward(self,ids,split=True,stats=None):
        ids=np.asarray(ids)
        if ids.ndim!=1 or not 1<=len(ids)<=self.m.max_tokens or not np.issubdtype(ids.dtype,np.integer) or np.any(ids<0) or np.any(ids>=self.m.vocab):raise ValueError("invalid input ids")
        a=np.ascontiguousarray(ids,dtype=np.uint16);n=len(a);out=np.empty((n,self.d),np.float32);lib=self.lib
        # Both endpoints have a separate scratch on actual hardware.
        work=np.empty(lib.p4_enc_split_workspace(C.byref(self.m),n),np.float32)
        e,et=self.reduced({0,1})
        t=time.perf_counter_ns()
        rc=lib.p4_enc_embed(C.byref(e),b.address(a),n,b.address(out),out.size)
        if rc:raise ValueError("embed")
        for l in range(self.m.layers):
            m,mt=self.reduced(set(range(2+12*l,2+12*(l+1))))
            rc=lib.p4_enc_layer(C.byref(m),l,b.address(out),n,out.size,b.address(work),work.size)
            if rc:raise ValueError("layer")
            if l==0:
                t1=time.perf_counter_ns()
                wire=out.astype(np.float16);out=wire.astype(np.float32)
                t2=time.perf_counter_ns()
        z,zt=self.reduced({2+12*self.m.layers,3+12*self.m.layers})
        if lib.p4_enc_final(C.byref(z),b.address(out),n,out.size):raise ValueError("final")
        t3=time.perf_counter_ns()
        out=out.astype(np.float16).astype(np.float32)
        if stats is not None:stats.append(((t1-t)/1e6,(t2-t1)/1e6,(t3-t2)/1e6,(time.perf_counter_ns()-t3)/1e6))
        return out
    def predict(self,x):
        y=super().predict(x).astype(np.float16).astype(np.float32)
        if not np.isfinite(y).all():raise ValueError("nonfinite transfer")
        return y
def assessment(pack,full,ref,X,cfg,mid,seed):
    ctx,mask=j.masked_block(X,mid,.3,seed)
    h=pack.c_batch(ctx);y=pack.c_batch(X);pr=np.stack([pack.predict(z) for z in h])
    hn=full.c_batch(ctx);yn=full.c_batch(X);pn=np.stack([full.predict(z) for z in hn])
    err=max(float(np.max(abs(h-hn))),float(np.max(abs(y-yn))),float(np.max(abs(pr-pn))))
    return dict(native=b.metrics(X,mask,h,y,pr),fixed=b.metrics(X,mask,h,j.encode(ref,X,*cfg),pr),wire_max_abs=err)
def run(out):
    seq,dev,audit,mid,digest,_=s.fresh_data(True);cfg=(32,64,2,4);rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        lib,stack=b.build(tmp)
        for seed in (42,43,44,45,46):
            ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
            P,Y,W,_,_=p.fit(ref,ref,pred,seq,cfg,mid,seed,"shared",48,reg=.15,regularizer=s.floor60)
            for bits in (2,3):
                pp,_,ww,_,_=p.fit(P,Y,W,seq,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=s.floor60)
                full=b.Packed(pp,ww,bits,cfg,lib);wire=Wire(pp,ww,bits,cfg,lib)
                base=Wire(ref,pred,bits,cfg,lib);basefull=b.Packed(ref,pred,bits,cfg,lib)
                db=assessment(base,basefull,ref,dev,cfg,mid,12345)
                da=assessment(wire,full,ref,dev,cfg,mid,12345);aa=assessment(wire,full,ref,audit,cfg,mid,54321)
                st=[]
                for _ in range(15):wire.forward(audit[0],stats=st)
                stage=[statistics.median(c) for c in zip(*st)]
                # stage 0 embedding+layer0; stage1 layer1+final+predictor
                first=sum(wire.payloads[:2+12]);second=sum(wire.payloads[2+12:])
                n=32;d=64;f16=n*d*2
                row=dict(seed=seed,bits=bits,gate=s.gate_detail(da,db),dev=da,audit=aa,stage_ms_host=stage,p4_payload=first,c6_payload=second,workspace_each=lib.p4_enc_split_workspace(C.byref(wire.m),n)*4,activation_each=n*d*4,link_bytes_each_direction=f16,
                         raw_sdio_ms_optimistic=1000*(f16/(72e6/8)+f16/(80e6/8)),single_vector_return_ms_optimistic=1000*(f16/(72e6/8)+128/(80e6/8)))
                rows.append(row);print(json.dumps(row,allow_nan=False),flush=True)
    Path(out).write_text(json.dumps(dict(rows=rows,corpus_sha256=digest,assumptions="Actual host stage APIs; FP16 boundary both directions, no SDIO I/O. Raw published ESP-Hosted example 72/80 Mbit/s used only for optimistic wire serialization estimate, excludes scheduling/protocol/CPU/contention.",source="https://github.com/espressif/esp-hosted-mcu/blob/main/docs/design/performance.md"),indent=2,allow_nan=False)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);run(a.parse_args().out)
