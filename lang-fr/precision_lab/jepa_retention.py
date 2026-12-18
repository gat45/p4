"""Diagnostic and guarded QAT experiment; no runtime/inference changes.
Run from lang-fr with the exact INT3 or ternary G32 master. All generated weights stay local.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,hashlib,json,math,time
from pathlib import Path
import numpy as np
import bpe,corpus_full as cf,quant_transformer as legacy,transformer as tr
from . import mixed,auto_train as at,llm_jepa as old

# Fresh synthetic formulations, locked before execution. Labels match old task.
FRESH={
 "heure":["Je dois partir bientôt : quelle heure est-il maintenant ?","Quel moment précis de la journée affiche ta montre ?","Indique seulement l'heure actuelle.","Peux-tu me situer dans la journée avec l'horloge ?"],
 "meteo":["Dois-je prévoir un imperméable pour sortir ?","Comment s'annonce le temps dehors aujourd'hui ?","Le bulletin annonce-t-il des averses ?","Je prépare une promenade, est-ce que le ciel restera dégagé ?"],
 "batterie":["Le voyant de charge est-il presque vide ?","Je pars sans chargeur, combien reste-t-il ?","Indique la réserve électrique de l'appareil.","Est-ce que ton accumulateur nécessite une recharge ?"],
 "musique":["Je voudrais entendre un morceau instrumental.","Fais jouer une piste de musique.","Un titre pour accompagner la promenade ?","Mets un morceau à écouter, pas une alarme."],
 "lumiere":["Il fait sombre, augmente la luminosité de la lampe.","J'aimerais éclairer davantage la table.","Rends l'éclairage plus doux.","Je voudrais éteindre l'éclairage de la chambre."],
 "temperature":["J'ai froid ici, que mesure le thermomètre ?","Indique la température ambiante en degrés.","Je veux une mesure de chaleur de la pièce.","Le capteur thermique affiche quelle valeur ?"],
 "minuteur":["Avertis-moi quand trois minutes seront écoulées.","Je veux compter à rebours pendant une minute.","Lance un décompte de soixante secondes.","Mesure le temps écoulé depuis maintenant."],
 "memoire":["Retrouve ce que je t'ai demandé de conserver hier.","Relis une entrée de mon carnet de souvenirs.","Affiche mes anciennes notes enregistrées.","Peux-tu retrouver un renseignement que j'avais mémorisé ?"]
}
def dot(a,b,keys):return sum(float(np.vdot(a[k].astype(np.float64),b[k].astype(np.float64))) for k in keys)
def norm(a,keys):return math.sqrt(max(0.,dot(a,a,keys)))
def cos(a,b,keys):
    na,nb=norm(a,keys),norm(b,keys)
    return dot(a,b,keys)/max(na*nb,1e-20)
def project(direction,reference,keys):
    """Project actual descent direction, not the pre-Adam gradient."""
    r2=dot(reference,reference,keys);cross=dot(direction,reference,keys)
    if cross>=0 or r2<=1e-20:return {k:direction[k].copy() for k in keys},False
    return {k:(direction[k]-np.float32(cross/r2)*reference[k]).astype(np.float32) for k in keys},True

def contrastive(a,b,labels,temp=.2):
    """Query->all unique class prototypes; no within-class false negatives."""
    if a.ndim!=2 or b.ndim!=2 or a.shape[1]!=b.shape[1] or temp<=0:raise ValueError("invalid shape/temperature")
    ids=np.asarray(labels);na=np.linalg.norm(a,axis=1,keepdims=True);nb=np.linalg.norm(b,axis=1,keepdims=True)
    if ids.shape!=(len(a),) or not np.issubdtype(ids.dtype,np.integer) or (ids<0).any() or (ids>=len(b)).any() or not (np.isfinite(na).all() and np.isfinite(nb).all()) or (na<=1e-8).any() or (nb<=1e-8).any():raise ValueError("invalid labels or latent norm")
    u=a/na;v=b/nb;logits=(u@v.T)/temp
    lp=at.logs(logits);loss=-float(lp[np.arange(len(a)),ids].mean())
    d=np.exp(lp);d[np.arange(len(a)),ids]-=1;d/=len(a)*temp
    du=d@v;dv=d.T@u
    return loss,(du-u*(du*u).sum(1,keepdims=True))/na,(dv-v*(dv*v).sum(1,keepdims=True))/nb
def aux_contrastive(P,x,ix,proto,ip,labels,cfg,weight):
    a=old.last(P,x,ix,cfg);b=old.last(P,proto,ip,cfg)
    l,ga,gb=contrastive(a,b,labels)
    def branch(inputs,idx,derivative):
        def obj(h):
            grad=np.zeros_like(h);grad[np.arange(len(h)),idx]=weight*derivative
            return 0.,grad
        return tr.loss_and_grad(P,inputs,np.zeros_like(inputs),*cfg,language_weight=0.,hidden_objective=obj)[1]
    g=branch(x,ix,ga);q=branch(proto,ip,gb)
    return weight*l,{k:g[k]+q[k] for k in g}
def fresh_data(tok,T):
    # Reuse exact data encoding without modifying global fixture.
    original=old.FIXTURE
    try:
        old.FIXTURE=FRESH
        return old.data(tok,T,0,4)
    finally:old.FIXTURE=original
def richer(P,D,cfg,tok,proto,ip):
    res=old.scores(P,D,cfg,tok);h=old.last(P,D[2],D[3],cfg);v=old.last(P,proto,ip,cfg)
    hn=h/np.maximum(np.linalg.norm(h,axis=1,keepdims=True),1e-8)
    vn=v/np.maximum(np.linalg.norm(v,axis=1,keepdims=True),1e-8)
    sim=hn@vn.T;ids=np.asarray(D[-1])
    pos=sim[np.arange(len(ids)),ids];neg=sim.copy();neg[np.arange(len(ids)),ids]=-np.inf
    allneg=sim[~np.eye(len(v),dtype=bool)[ids]].reshape(len(ids),len(v)-1)
    pair=vn@vn.T
    res.update(negative_cos=float(allneg.mean()),margin=float((pos-neg.max(1)).mean()),prototype_offdiag=float(pair[~np.eye(len(v),dtype=bool)].mean()))
    return res
def guard_ok(current,initial):
    return all(np.isfinite([current["nll"],current["top1"],current["kl"]])) and current["nll"]<=initial["nll"]+.008 and current["top1"]>=initial["top1"]-.01 and current["kl"]<=initial["kl"]+.02
def gate(dev,anchor,base):
    return bool(dev["response_nll"]<base["dev"]["response_nll"]-.001 and anchor["nll"]<=base["anchor"]["nll"]+.01 and anchor["top1"]>=base["anchor"]["top1"]-.005 and anchor["kl"]<=base["anchor"]["kl"]+.015 and dev["effective_rank"]>=.5*base["dev"]["effective_rank"])
def copy(P):return {k:v.copy() for k,v in P.items()}
def fit(parent,teacher,profile,train,replay,guard,cfg,proto,ip,steps,seed,method,task_w,lr,aux_w,quantizer=None,frozen=()):
    quantizer=quantizer or (lambda P:mixed.quantize(P,profile))
    keys=[k for k in profile if k not in frozen];P=copy(parent);m={k:np.zeros_like(P[k]) for k in keys};v=copy(m);seq,mask,x,ix,y,iy,labels=train
    labels=np.asarray(labels);rng=np.random.default_rng(seed);trace=[];adam_t=0;accepted=0;rejected=0
    gbase=at.metrics({"p":quantizer(P)},teacher,guard,cfg)["p"] if method=="protected" else None
    t0=time.monotonic()
    for step in range(1,steps+1):
        ids=rng.integers(len(seq),size=4);r=replay[rng.integers(len(replay),size=4)]
        Q=quantizer(P)
        task,tg=tr.loss_and_grad(Q,seq[ids,:-1],seq[ids,1:],*cfg,target_mask=mask[ids])
        teacher_p=at.probs(tr.forward(teacher,r[:,:-1],*cfg))
        kd,rg=tr.loss_and_grad(Q,r[:,:-1],r[:,1:],*cfg,teacher_probs=teacher_p,kd_weight=.5)
        j=0.;jg={k:np.zeros_like(P[k]) for k in keys}
        if method=="cosine":j,jg=old.auxiliary(Q,x[ids],ix[ids],y[ids],iy[ids],cfg,aux_w)
        if method in ("contrastive","protected"):j,jg=aux_contrastive(Q,x[ids],ix[ids],proto,ip,labels[ids],cfg,aux_w)
        g={k:task_w*tg[k]+(1-task_w)*rg[k]+jg[k] for k in keys}
        if not np.isfinite(task+kd+j) or any(not np.isfinite(w).all() for w in g.values()):raise ValueError("nonfinite training")
        if method=="protected" and (step-1)%4==0:
            saved=(copy(P),copy(m),copy(v),adam_t)
        clip=min(1.,1./max(1e-12,norm(g,keys)));adam_t+=1
        for k in keys:
            grad=clip*g[k];m[k]=.9*m[k]+.1*grad;v[k]=.999*v[k]+.001*grad**2
        direction={k:(m[k]/(1-.9**adam_t))/(np.sqrt(v[k]/(1-.999**adam_t))+1e-8) for k in keys}
        before=cos(direction,rg,keys);projected=False
        if method=="protected":direction,projected=project(direction,rg,keys)
        after=cos(direction,rg,keys)
        for k in keys:P[k]-=lr*direction[k]
        row=dict(step=step,task=task,replay=kd,jepa=j,task_replay_cos=cos(tg,rg,keys),aux_replay_cos=cos(jg,rg,keys) if aux_w else None,task_norm=norm(tg,keys),replay_norm=norm(rg,keys),aux_norm=norm(jg,keys),direction_before_cos=before,direction_after_cos=after,projected=projected)
        if method=="protected" and (step%4==0 or step==steps):
            gm=at.metrics({"p":quantizer(P)},teacher,guard,cfg)["p"]
            ok=guard_ok(gm,gbase);row["guard"]=gm;row["block_accepted"]=bool(ok)
            if ok:accepted+=1
            else:P,m,v,adam_t=saved;rejected+=1
        trace.append(row)
    return P,trace,dict(seconds=time.monotonic()-t0,accepted_blocks=accepted,rejected_blocks=rejected,optimizer_steps=adam_t)

def fixed_quantizer(parent,profile):
    """Lock the parent binary16 scale grid and retain the same physical format."""
    scales={k:mixed.quant_group(parent[k],*profile[k])[2].astype(np.float32) for k in profile}
    def quantize(P):
        out={}
        for k,w in P.items():
            if k not in profile:out[k]=w.copy();continue
            bits,group=profile[k];limit=2**(bits-1)-1
            g=np.pad(w.reshape(-1),(0,(-w.size)%group)).reshape(-1,group)
            sc=scales[k][:,None]
            q=np.clip(np.rint(g/sc),-limit,limit).astype(np.int8)
            out[k]=(q*sc).reshape(-1)[:w.size].reshape(w.shape)
        return out
    return quantize

def run(args):
    source,dim,teacher,matrices,total=legacy.read_header();cfg=tuple(dim[k] for k in ("T","D","L","H","F"));T=cfg[0]
    profile={v[0]:(args.bits,32) for v in matrices.values()};vector_bytes=total-sum(q.nbytes+sc.nbytes for _,_,q,sc in matrices.values())
    with np.load(args.master,allow_pickle=False) as f:parent={k:f[k] for k in f.files}
    if set(parent)!=set(teacher) or any(parent[k].shape!=teacher[k].shape or parent[k].dtype!=np.float32 or not np.isfinite(parent[k]).all() or (k not in profile and not np.array_equal(parent[k],teacher[k])) for k in teacher):raise ValueError("invalid master")
    args.out.mkdir(parents=True,exist_ok=True)
    h=args.out/"parent_check.h";parent_q,payload=mixed.export(parent,profile,source,matrices,vector_bytes,h)
    if old.sha(h)!=args.parent_header_sha256:raise ValueError("parent header digest mismatch")
    h.unlink()
    stories,corpus_sha=cf.load_full();tok=bpe.train_bpe(stories[:900],dim["VOCAB"])
    assert bpe.encode("Le petit chat",tok)==[527,374,795]
    assert set(FRESH)==set(old.FIXTURE) and not set(sum(FRESH.values(),[]))&set(sum(old.FIXTURE.values(),[]))
    train=old.data(tok,T,0,6);dev=old.data(tok,T,6,9);audit=fresh_data(tok,T)
    proto,ip=old.pad([bpe.encode(" "+label,tok) for label in old.LABELS],T)
    replay=at.chunks(stories[:760],tok,T)
    rng=np.random.default_rng(42);a=at.chunks(stories[840:900],tok,T);anchor=a[rng.choice(len(a),64,replace=False)]
    g=at.chunks(stories[760:840],tok,T);guard=g[np.random.default_rng(20261218).choice(len(g),16,replace=False)]
    l=at.chunks(stories[900:],tok,T);locked=l[np.random.default_rng(20261218).choice(len(l),64,replace=False)]
    def qmetrics(P,dataset):return at.metrics({"p":P},teacher,dataset,cfg)["p"]
    def assessment(P,quantizer=None):
        Q=(quantizer(P) if quantizer else mixed.quantize(P,profile))
        a=qmetrics(Q,anchor);fp=qmetrics(P,anchor)
        d=richer(Q,dev,cfg,tok,proto,ip)
        return dict(dev=d,anchor=a,master_anchor=fp,quant_gap_nll=a["nll"]-fp["nll"])
    base=assessment(parent)
    base["fresh"]=richer(parent_q,audit,cfg,tok,proto,ip);base["locked_story"]=qmetrics(parent_q,locked)
    result=dict(base=base,bits=args.bits,payload_bytes=payload,source_sha256=old.sha(legacy.HEADER),parent_header_sha256=args.parent_header_sha256,corpus_sha256=corpus_sha,fresh_fixture_sha256=hashlib.sha256(json.dumps(FRESH,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),arms=[],evaluation="new synthetic formulations locked before training, old story audit aggregate used historically; no external evaluation corpus")
    plans=[]
    fixed=fixed_quantizer(parent,profile)
    assert all(np.array_equal(w,parent_q[k]) for k,w in fixed(parent).items()),"fixed scale round-trip changed parent"
    if args.cycle=="diagnostic":
        plans=[("replay",42,24,0.,2e-4,0.,"dynamic",()),("ce",42,24,.5,2e-4,0.,"dynamic",()),("cosine",42,24,.5,2e-4,.5,"dynamic",())]
        for seed in args.seeds:
            plans += [(name,seed,args.steps,.15,5e-5,w,"dynamic",()) for name,w in [("ce",0.),("cosine",.1),("contrastive",.3),("protected",.3)]]
    else:
        for seed in args.seeds:
            plans += [(name,seed,args.steps,.05,5e-5,w,quant,frozen) for name,w,quant,frozen in [("ce",0.,"dynamic",()),("contrastive",.2,"dynamic",()),("contrastive",.2,"fixed",()),("ce",0.,"fixed",("wte","wpe")),("contrastive",.2,"fixed",("wte","wpe"))]]
    print("base",json.dumps(base),flush=True)
    # Selection on dev+anchor only; fresh and locked story evaluated after all decisions.
    retained=[]
    for method,seed,steps,t_w,lr,j_w,quant,frozen in plans:
        qfun=fixed if quant=="fixed" else None
        P,trace,counts=fit(parent,teacher,profile,train,replay,guard,cfg,proto,ip,steps,seed,method,t_w,lr,j_w,qfun,frozen)
        assert all(np.array_equal(parent[k],P[k]) for k in frozen)
        a=assessment(P,qfun);ok=gate(a["dev"],a["anchor"],base);Q=qfun(P) if qfun else mixed.quantize(P,profile)
        changed=sum(int(np.count_nonzero(Q[k]!=parent_q[k])) for k in profile)
        row=dict(method=method,seed=seed,steps=steps,task_weight=t_w,lr=lr,aux_weight=j_w,quantizer=quant,frozen=list(frozen),changed_dequant_values=changed,gate=ok,**a,**counts,trace=trace)
        retained.append(Q);result["arms"].append(row)
        print("arm",json.dumps({k:v for k,v in row.items() if k!="trace"}),flush=True)
        (args.out/"progress.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    for row,Q in zip(result["arms"],retained):
        row["fresh"]=richer(Q,audit,cfg,tok,proto,ip)
        row["locked_story"]=qmetrics(Q,locked)
    (args.out/"results.json").write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    return result
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--master",type=Path,required=True);p.add_argument("--parent-header-sha256",required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--bits",type=int,choices=[2,3],default=3);p.add_argument("--steps",type=int,default=48);p.add_argument("--cycle",choices=["diagnostic","fixed"],default="diagnostic");p.add_argument("--seeds",type=int,nargs="+",default=[42,43]);a=p.parse_args()
    if not 4<=a.steps<=128 or a.steps%4 or not 1<=len(a.seeds)<=5 or len(set(a.seeds))!=len(a.seeds):p.error("bounded steps multiple of 4 and unique seeds")
    run(a)
