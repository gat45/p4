"""Bounded local QAT/KD on actual P4 Q8 export; no firmware auto-deployment.
Usage from lang-fr: python -m precision_lab.auto_train --out /tmp/precision_p4.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,hashlib,json,math,time
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf,transformer as tr,quant_transformer as legacy
from . import mixed,soup_bridge,checkpoint

def chunks(stories,tok,T):
    stream=[]
    for s in stories:stream.extend(bpe.encode(s,tok));stream.extend(bpe.encode("\n\n",tok))
    return tr.make_chunks(np.asarray(stream,np.int64),T)

def probs(z):
    x=z-z.max(axis=-1,keepdims=True)
    e=np.exp(x);return e/e.sum(axis=-1,keepdims=True)

def logs(z):
    x=z-z.max(axis=-1,keepdims=True)
    return x-np.log(np.exp(x).sum(axis=-1,keepdims=True))

def metrics(models,ref,data,cfg,batch=8):
    counts={k:np.zeros(4,np.float64) for k in models};nt=0
    for i in range(0,len(data),batch):
        ch=data[i:i+batch];y=ch[:,1:].ravel();x=ch[:,:-1]
        r=logs(tr.forward(ref,x,*cfg).reshape(-1,ref['wte'].shape[0]));p=np.exp(r)
        nt+=len(y)
        for k,M in models.items():
            l=r if M is ref else logs(tr.forward(M,x,*cfg).reshape(r.shape))
            counts[k]+=[-l[np.arange(len(y)),y].sum(dtype=np.float64),(l.argmax(1)==y).sum(),np.sum(p*(r-l),dtype=np.float64),(l.argmax(1)==r.argmax(1)).sum()]
    if not nt:raise ValueError("empty evaluation")
    return {k:dict(nll=float(v[0]/nt),ppl=math.exp(v[0]/nt),top1=float(v[1]/nt),kl=float(v[2]/nt),agreement=float(v[3]/nt),tokens=nt) for k,v in counts.items()}

def choose_mixed(P,keys,vbytes,budget,cal,cfg):
    """Single-tensor causal perturbations of G64-INT3, budgeted greedy proxy."""
    group=64
    opts={k:{b:mixed.quant_group(P[k],b,group)[0] for b in (2,3,4)} for k in keys}
    base={k:opts[k][3] if k in opts else w for k,w in P.items()}
    models={"base":base}
    for k in keys:
        for b in (2,4):models[k+":"+str(b)]={**base,k:opts[k][b]}
    scores=metrics(models,P,cal,cfg)
    obj=lambda a:a["nll"]+.25*a["kl"]
    ref=obj(scores["base"])
    # Estimate marginal gains from the single-matrix contrasts. Re-evaluate the combined model.
    gain={k:{3:obj(scores[k+":2"])-ref,4:ref-obj(scores[k+":4"])} for k in keys}
    profile={k:(2,group) for k in keys}
    while True:
        candidates=[]
        for k,(b,g) in profile.items():
            if b==4:continue
            nxt={**profile,k:(b+1,g)}
            cost=mixed.payload(P,nxt,vbytes)-mixed.payload(P,profile,vbytes)
            if mixed.payload(P,nxt,vbytes)<=budget and gain[k][b+1]>0:
                candidates.append((gain[k][b+1]/max(cost,1),k,nxt))
        if not candidates:break
        _,_,profile=max(candidates,key=lambda x:(x[0],x[1]))
    return profile,gain

def make_batches(parent,teacher,train,cfg,rng,steps,batch,soup=None):
    pool=train[rng.choice(len(train),min(64,len(train)),replace=False)]
    q=mixed.quantize(parent[0],parent[1])
    rr=logs(tr.forward(teacher,pool[:,:-1],*cfg));pp=np.exp(rr)
    zz=logs(tr.forward(q,pool[:,:-1],*cfg))
    kl=np.sum(pp*(rr-zz),axis=-1).mean(axis=-1)
    hard=pool[np.argsort(kl)[-max(4,len(pool)//4):]]
    batches=[]
    for step in range(steps):
        if soup is not None and step%4==3:
            seq,mask=soup;idx=rng.integers(len(seq),size=batch);batches.append((seq[idx],mask[idx],None))
        else:
            replay=train[rng.integers(len(train),size=batch-batch//2)]
            selected=hard[rng.integers(len(hard),size=batch//2)]
            ch=np.concatenate((replay,selected));tp=probs(tr.forward(teacher,ch[:,:-1],*cfg))
            batches.append((ch,None,tp))
    return batches

def update(parent,profile,batches,cfg,kd,lr=2e-4):
    # Master weights live on host, only 2D matrices train. BQ vectors frozen.
    P={k:w.copy() for k,w in parent.items()}
    m={k:np.zeros_like(P[k]) for k in profile};v={k:np.zeros_like(P[k]) for k in profile}
    losses=[]
    for step,(ch,mask,tp) in enumerate(batches,1):
        Q=mixed.quantize(P,profile)
        loss,g=tr.loss_and_grad(Q,ch[:,:-1],ch[:,1:],*cfg,teacher_probs=tp,kd_weight=kd if tp is not None else 0,target_mask=mask)
        if not np.isfinite(loss) or any(not np.isfinite(g[k]).all() for k in profile):
            return None,losses
        scale=min(1.,1./max(1e-12,math.sqrt(sum(float(np.sum(g[k]**2)) for k in profile))))
        for k in profile:
            grad=scale*g[k];m[k]=.9*m[k]+.1*grad;v[k]=.999*v[k]+.001*grad**2
            P[k]-=lr*(m[k]/(1-.9**step))/(np.sqrt(v[k]/(1-.999**step))+1e-8)
        losses.append(float(loss))
    return P,losses

def accept(parent,cand,anchor_parent,anchor_cand):
    # predeclared validation/anchor constraints; final audit never participates.
    vals=[parent["nll"],cand["nll"],parent["top1"],cand["top1"],parent["kl"],cand["kl"],anchor_parent["nll"],anchor_cand["nll"],anchor_parent["top1"],anchor_cand["top1"]]
    return (all(np.isfinite(vals)) and cand["nll"]<parent["nll"]-.001 and
            cand["top1"]>=parent["top1"]-.005 and cand["kl"]<=parent["kl"]+.03 and
            anchor_cand["nll"]<=anchor_parent["nll"]+.01 and anchor_cand["top1"]>=anchor_parent["top1"]-.005)

def loop(P,profile,teacher,train,dev,anchor,cfg,steps,rounds,seed,soup=None):
    parent={k:w.copy() for k,w in P.items()};history=[]
    for r in range(rounds):
        q0=mixed.quantize(parent,profile);d0=metrics({"p":q0},teacher,dev,cfg)["p"];a0=metrics({"p":q0},teacher,anchor,cfg)["p"]
        rng=np.random.default_rng(seed+r)
        batches=make_batches((parent,profile),teacher,train,cfg,rng,steps,4,soup)
        row={"round":r+1,"parent_dev":d0,"parent_anchor":a0,"steps_each":steps,"candidates":{}}
        valid=[]
        for name,kd in (("qat_ce",0.),("qat_kd",.5)):
            cand,loss=update(parent,profile,batches,cfg,kd)
            if cand is None:row["candidates"][name]={"finite":False};continue
            Q=mixed.quantize(cand,profile);d=metrics({"c":Q},teacher,dev,cfg)["c"];a=metrics({"c":Q},teacher,anchor,cfg)["c"]
            ok=accept(d0,d,a0,a)
            row["candidates"][name]={"finite":True,"dev":d,"anchor":a,"accepted_by_gate":bool(ok),"first_loss":loss[0],"last_loss":loss[-1]}
            if ok:valid.append((d["nll"],name,cand))
        if valid:
            _,winner,parent=min(valid,key=lambda x:x[0]);row["decision"]=winner
        else:row["decision"]="rollback_stop"
        history.append(row);print("round",r+1,row["decision"],"dev_ppl",d0["ppl"],flush=True)
        if not valid:break
    return parent,history

def ood_chunks(path,tok,T):
    rows=json.loads(Path(path).read_text())["rows"]
    # deterministic 32 row indices from the checked-in dialogue corpus.
    chosen=[x for x in rows if int(x["row_idx"])%70==0 and int(x["row_idx"])<2240]
    texts=["\n".join(f"{m['role']}: {m['content']}" for m in x["row"]["messages"]) for x in chosen]
    return chunks(texts,tok,T),hashlib.sha256(json.dumps(chosen,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),len(texts),texts

def run(args):
    out=args.out;out.mkdir(parents=True,exist_ok=True)
    source,dim,P,matrices,total=legacy.read_header();cfg=tuple(dim[k] for k in ("T","D","L","H","F"));T=cfg[0]
    keys=[v[0] for v in matrices.values()]
    vbytes=total-sum(q.nbytes+sc.nbytes for _,_,q,sc in matrices.values())
    stories,digest=cf.load_full();tok=bpe.train_bpe(stories[:900],dim["VOCAB"])
    assert bpe.encode("Le petit chat",tok)==[527,374,795]
    train=chunks(stories[:760],tok,T);devall=chunks(stories[760:840],tok,T);anchorall=chunks(stories[840:900],tok,T);test=chunks(stories[900:],tok,T)
    rng=np.random.default_rng(args.seed)
    sample=lambda d,n:d[rng.choice(len(d),min(len(d),n),replace=False)]
    cal=sample(train,12);dev=sample(devall,64);anchor=sample(anchorall,64)
    budget=args.budget
    p32={k:(3,32) for k in keys};p64={k:(3,64) for k in keys};tern={k:(2,32) for k in keys}
    profiles={"G32_INT3":p32,"G64_INT3":p64,"G32_TERNARY":tern}
    gain={}
    if args.fixed_profile is None:
        plan,gain=choose_mixed(P,keys,vbytes,budget,cal,cfg)
        profiles["MIXED"]=plan
    variants={k:mixed.quantize(P,p) for k,p in profiles.items()}
    devm=metrics(variants,P,dev,cfg)
    sizes={k:mixed.payload(P,p,vbytes) for k,p in profiles.items()}
    eligible=[k for k in profiles if k!="G32_TERNARY" and sizes[k]<=budget]
    if not eligible or (args.fixed_profile and args.fixed_profile not in eligible):raise ValueError("no eligible INT3 profile")
    selected=args.fixed_profile or min(eligible,key=lambda k:(devm[k]["nll"],sizes[k]))
    print("PTQ",[(k,sizes[k],round(devm[k]["ppl"],3)) for k in profiles],"selected",selected,flush=True)
    soup=None;soup_meta=None
    if bool(args.soup_data)!=bool(args.soup_review):raise ValueError("SOUP data and review must be supplied together")
    if args.soup_data:
        if not args.soup_review:raise ValueError("SOUP manifest required")
        blocked=stories[760:]
        if args.dialogues:blocked=blocked+ood_chunks(args.dialogues,tok,T)[3]
        seq,mask,soup_meta=soup_bridge.ingest(args.soup_data,args.soup_review,tok,T,blocked=blocked)
        soup=(seq,mask)
    trained={};hist={};round_totals={};checkpoint_meta={}
    source_sha=hashlib.sha256(legacy.HEADER.read_bytes()).hexdigest()
    tok_sha=hashlib.sha256(json.dumps(tok,sort_keys=True).encode()).hexdigest()
    names={selected:"INT3_SELECTED","G32_TERNARY":"TERNARY"}
    for k in (selected,"G32_TERNARY"):
        initial,previous=P,0
        if args.resume_dir:
            initial,previous=checkpoint.load(args.resume_dir/(names[k]+"_master.npz"),P,profiles[k],source_sha,tok_sha)
        master,h=loop(initial,profiles[k],P,train,dev,anchor,cfg,args.steps,min(args.rounds,6-previous),args.seed+previous,soup)
        trained[k]=master;hist[k]=h;round_totals[k]=previous+len(h)
    # Export candidate checkpoints only after validation selection, not activated.
    names={selected:"INT3_SELECTED","G32_TERNARY":"TERNARY"}
    cpar={};quantized={}
    for k,master in trained.items():
        name=names[k];header=out/(name+".h");dq,size=mixed.export(master,profiles[k],source,matrices,vbytes,header)
        sub=out/name;sub.mkdir(exist_ok=True)
        seq=list(test[0,:-1]);seq2=list(test[-1,:-1])
        cpar[k]=legacy.run_c(header,dq,dim,[seq,seq2],sub)
        assert size==sizes[k]
        quantized[k]=dq
        checkpoint_meta[k]=checkpoint.save(out/(name+"_master.npz"),master,profiles[k],source_sha,tok_sha,round_totals[k])
    # Official test and OOD only now; not used by selection or training.
    finalmods={"Q8":P,"selected_ptq":variants[selected],"selected_qat":quantized[selected],"ternary_ptq":variants["G32_TERNARY"],"ternary_qat":quantized["G32_TERNARY"]}
    # Compare identical previous INT3/ternary row PTQ using original quantizer.
    for name,b in (("legacy_INT3",3),("legacy_ternary",2)):
        mod={k:w.copy() for k,w in P.items()}
        for k in keys:
            q,sc=legacy.quant_rows(P[k],2**(b-1)-1);mod[k]=q.astype(np.float32)*sc[:,None]
        finalmods[name]=mod
    final=metrics(finalmods,P,test,cfg)
    ood=None
    if args.dialogues:
        d,dhash,n,texts=ood_chunks(args.dialogues,tok,T)
        ood={"rows":n,"subset_sha256":dhash,"metrics":metrics(finalmods,P,d,cfg)}
    result={"source_header_sha256":hashlib.sha256(legacy.HEADER.read_bytes()).hexdigest(),"corpus_sha256":digest,"tokenizer_sha256":hashlib.sha256(json.dumps(tok,sort_keys=True).encode()).hexdigest(),"seed":args.seed,"steps_each":args.steps,"round_limit":args.rounds,"splits":{"train_stories":[0,760],"dev_stories":[760,840],"anchor_stories":[840,900],"audit_stories":[900,1000],"dev_windows":len(dev),"anchor_windows":len(anchor),"audit_windows":len(test),"note":"Parent trained on 0:900, dev/anchor disjoint from new updates only; audit previously used for aggregate benchmark; OOD dialogue separate domain."},"payload_bytes":sizes,"budget":budget,"profiles":profiles,"calibration_gain_proxy":gain,"dev_ptq":devm,"selected":selected,"training":hist,"audit":final,"ood":ood,"c_parity":cpar,"soup":soup_meta,"checkpoints":checkpoint_meta,"deployment":"experimental headers and master checkpoints only; Q8 production unchanged"}
    (out/"results.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print("FINAL",json.dumps({k:{'ppl':v['ppl'],'top1':v['top1'],'kl':v['kl']} for k,v in final.items()},indent=2),flush=True)
    return result
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--out",type=Path,required=True);ap.add_argument("--steps",type=int,default=16);ap.add_argument("--rounds",type=int,default=2);ap.add_argument("--seed",type=int,default=42)
    ap.add_argument("--budget",type=int,default=136820);ap.add_argument("--fixed-profile",choices=("G32_INT3","G64_INT3"))
    ap.add_argument("--resume-dir",type=Path);ap.add_argument("--dialogues",type=Path);ap.add_argument("--soup-data",type=Path);ap.add_argument("--soup-review",type=Path)
    a=ap.parse_args()
    if not 1<=a.steps<=256 or not 1<=a.rounds<=3:ap.error("bounded steps 1..256, rounds 1..3")
    run(a)
