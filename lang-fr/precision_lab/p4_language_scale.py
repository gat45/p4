"""One fixed larger-scale follow-up. New 1024 vocabulary, held-out story band.
Do not compare PPL directly across different tokenizers. Host only."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,json,hashlib,time
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf
from . import p4_language_core as lab,p4_bounded_mingru as rec

def run(out):
    lab.VOCAB=1024
    stories,digest=cf.load_full();tok=bpe.train_bpe(stories[:200],1024)
    train=lab.window(stories[:200],tok);dev=lab.window(stories[760:840],tok);test=lab.window(stories[840:900],tok)
    known=set(map(tuple,train));dev=np.array([r for r in dev if tuple(r) not in known])
    known.update(map(tuple,dev));test=np.array([r for r in test if tuple(r) not in known])
    dev=dev[np.random.default_rng(2026121833).choice(len(dev),128,replace=False)]
    test=test[np.random.default_rng(2026121834).choice(len(test),256,replace=False)]
    arms=[("dense3_96","transformer",96,3,False),("one_144","transformer",144,1,False),("mingru224","gru",224,1,True)]
    result=dict(corpus_sha256=digest,seed_list=[63,64,65],steps=256,batch=8,tokenizer_vocab=1024,context=32,train_windows=len(train),dev_windows=len(dev),test_windows=len(test),split_sha={k:hashlib.sha256(a.tobytes()).hexdigest() for k,a in (("train",train),("dev",dev),("test",test))},
       notes="Follow-up decided after small-scale comparison; new seed/width/vocabulary and audit band, same corpus previously used by other models. No native QAT or C runtime. Near-match unique parameters, unequal FLOPs. No tuning on audit.",rows=[])
    for seed in result["seed_list"]:
        for arm in arms:
            name,kind,d,L,_=arm;start=time.monotonic()
            if kind=="gru":
                P,trace=rec.fit(rec.init(seed,d,1024),train,seed,256,.002)
                assess=lambda M,X:rec.metrics(M,X)
            else:
                P,trace=lab.step_train(lab.init(arm,seed),arm,train,seed,256,8,.002)
                assess=lambda M,X:lab.metrics(M,arm,X)
            row=dict(seed=seed,arm=name,width=d,depth=L,params=sum(v.size for v in P.values()),train_seconds=time.monotonic()-start,state_bytes_fp16=2*d if kind=="gru" else 4*L*d*lab.T,trace=trace,variants={})
            for bits in (0,2,3,4):
                M=lab.q(P,bits);row["variants"]["fp32" if not bits else "ptq"+str(bits)]=dict(payload=lab.payload(P,bits),dev=assess(M,dev),test=assess(M,test))
            result["rows"].append(row);Path(out).write_text(json.dumps(result,separators=(",",":"),allow_nan=False)+"\n")
            print(seed,name,row["params"],{k:round(v["test"]["ppl"],2) for k,v in row["variants"].items()},flush=True)
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--out",required=True);run(a.parse_args().out)
