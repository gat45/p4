"""Reviewed offline SOUP Alpaca/ChatML JSONL -> student token examples.
No remote execution, no API credentials, no assumption of shared tokenizers.
"""
import hashlib,json,re,unicodedata
from pathlib import Path
import numpy as np
import bpe

def normalize(s):
    return " ".join(unicodedata.normalize("NFKC",s).casefold().split())

def ingest(path,manifest,tok,context,blocked=()):
    raw=Path(path).read_bytes()
    if len(raw)>8_000_000:raise ValueError("dataset too large")
    m=json.loads(Path(manifest).read_text())
    sha=hashlib.sha256(raw).hexdigest()
    if m.get("sha256")!=sha or m.get("approved") is not True or not isinstance(m.get("reviewer"),str) or not m["reviewer"].strip() or m.get("split")!="train":
        raise ValueError("approved train manifest and matching sha256 required")
    if not isinstance(m.get("source"),str) or not m["source"].strip():raise ValueError("source required")
    rows=[json.loads(line) for line in raw.decode("utf8").splitlines() if line.strip()]
    if not 0<len(rows)<=1000:raise ValueError("invalid row count")
    blocked=[normalize(x) for x in blocked if normalize(x)]
    seen=set();seqs=[];masks=[]
    for row in rows:
        if not isinstance(row,dict):raise ValueError("invalid row")
        if "messages" in row:
            ms=row["messages"]
            if not isinstance(ms,list) or len(ms)!=2 or not all(isinstance(x,dict) for x in ms) or [x.get("role") for x in ms]!=["user","assistant"]:raise ValueError("single user/assistant ChatML pair required")
            prompt,answer=ms[0].get("content"),ms[1].get("content")
        else:
            prompt,answer=row.get("instruction"),row.get("output")
            inp=row.get("input","")
            if not isinstance(inp,str):raise ValueError("invalid input")
            if isinstance(prompt,str) and inp:prompt=prompt+"\n"+inp
        if not all(isinstance(x,str) and 0<len(x.strip())<=4096 for x in (prompt,answer)):raise ValueError("invalid text")
        p,a=normalize(prompt),normalize(answer)
        if p in seen or any(p==b or (len(p)>=32 and p in b) or (len(a)>=32 and a in b) for b in blocked):
            raise ValueError("duplicate or evaluation overlap")
        seen.add(p)
        prefix=bpe.encode("user: "+prompt+"\nassistant: ",tok)
        response=bpe.encode(answer,tok)
        if not prefix or not response or len(prefix)+len(response)>context+1:
            raise ValueError("example exceeds context; split explicitly")
        ids=prefix+response
        mask=np.zeros(context,np.float32);mask[len(prefix)-1:len(ids)-1]=1
        seqs.append(ids+[0]*(context+1-len(ids)));masks.append(mask)
    return np.asarray(seqs,np.int64),np.asarray(masks,np.float32),{"sha256":sha,"rows":len(rows),"source":m["source"],"supervised_tokens":int(np.sum(masks))}
