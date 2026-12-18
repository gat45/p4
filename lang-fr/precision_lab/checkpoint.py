"""Resumable offline master weights: identity, bounded rounds and atomic writes.
A valid digest is integrity, not trust or authorization; no firmware deployment.
"""
import hashlib,json,os,tempfile
from pathlib import Path
import numpy as np

def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def canonical(profile):return {k:list(v) for k,v in sorted(profile.items())}

def save(path,weights,profile,source,tokenizer,rounds):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if not 0<=rounds<=6:raise ValueError("round limit")
    if any(v.dtype!=np.float32 or not np.isfinite(v).all() for v in weights.values()):raise ValueError("invalid checkpoint weights")
    fd,tmp=tempfile.mkstemp(suffix=".npz",dir=path.parent);os.close(fd);tmp=Path(tmp)
    try:
        np.savez(tmp,**weights)
        meta={"schema":1,"sha256":digest(tmp),"source_sha256":source,"tokenizer_sha256":tokenizer,"profile":canonical(profile),"attempted_rounds":rounds}
        os.replace(tmp,path)
        mp=path.with_suffix(".json");ft=mp.with_suffix(".tmp")
        ft.write_text(json.dumps(meta,sort_keys=True,indent=2)+"\n");os.replace(ft,mp)
        return meta
    finally:
        if tmp.exists():tmp.unlink()

def load(path,base,profile,source,tokenizer):
    path=Path(path);m=json.loads(path.with_suffix(".json").read_text())
    if m.get("schema")!=1 or m.get("sha256")!=digest(path) or m.get("source_sha256")!=source or m.get("tokenizer_sha256")!=tokenizer or m.get("profile")!=canonical(profile):
        raise ValueError("checkpoint model/profile or digest mismatch")
    rounds=m.get("attempted_rounds")
    if type(rounds) is not int or not 0<=rounds<6:raise ValueError("round budget exhausted")
    with np.load(path,allow_pickle=False) as f:
        if set(f.files)!=set(base):raise ValueError("checkpoint keys mismatch")
        P={k:f[k] for k in f.files}
    for k,w in P.items():
        if w.dtype!=np.float32 or w.shape!=base[k].shape or not np.isfinite(w).all() or (k not in profile and not np.array_equal(w,base[k])):
            raise ValueError("checkpoint shape, values or frozen vector mismatch")
    return P,rounds
