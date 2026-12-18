"""Experimental LLM-JEPA-inspired k=0 two-view loss for P4. No inference changes.
Same-weight paired text views, symmetric cosine derivative; frozen Q8 replay KD.
Synthetic labels are offline classification only, not tool execution.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")
import argparse, hashlib, json, math, time
from pathlib import Path
import numpy as np
import bpe, corpus_full as cf, quant_transformer as legacy, transformer as tr
from . import mixed, auto_train as at

# Each category has disjoint phrase templates (6 training, 3 development, 3 audit).
# Values are tiny invented text-classification fixtures, never external actions.
FIXTURE = {
    "heure": ["Quelle heure est-il ?", "Donne-moi l'heure", "Il est quelle heure ?", "Affiche l'heure actuelle", "Je veux connaître l'heure", "Dis-moi l'heure", "Montre-moi l'horloge", "Peux-tu me donner l'heure ?", "Je cherche l'heure exacte", "On en est à quelle heure ?", "Que dit l'horloge ?", "Quelle heure indique la montre ?"],
    "meteo": ["Quel temps fait-il ?", "Va-t-il pleuvoir ?", "Donne la météo", "Quel temps dehors ?", "Vérifie la pluie", "Prévision météo du jour", "Est-ce qu'il fera beau ?", "Faut-il un parapluie ?", "Peux-tu consulter la météo ?", "Le ciel sera-t-il couvert ?", "Y aura-t-il du soleil ?", "Quel est le temps prévu ?"],
    "batterie": ["Quel est le niveau de batterie ?", "Combien de charge reste-t-il ?", "Affiche la batterie", "Dis-moi la charge", "Est-ce que la batterie est pleine ?", "Pourcentage de batterie", "Reste-t-il assez de charge ?", "Indique l'autonomie restante", "État de la batterie ?", "Faudra-t-il recharger bientôt ?", "Combien de pour cent restent ?", "Le niveau de charge est-il bas ?"],
    "musique": ["Mets de la musique", "Joue une chanson", "Lance un morceau", "Je veux écouter une chanson", "Mets un titre musical", "Joue de la musique", "Peux-tu jouer un air ?", "Fais-moi écouter un morceau", "Je voudrais une chanson", "Lance une piste audio musicale", "Un peu de musique s'il te plaît", "On écoute un titre ?"],
    "lumiere": ["Allume la lumière", "Éteins la lampe", "Règle l'éclairage", "Active la lampe", "Je veux de la lumière", "Diminue la luminosité", "Augmente l'éclairage", "Peux-tu allumer la lampe ?", "Rends la pièce plus claire", "Éclairage moins fort", "Fais un peu de lumière", "La lampe doit être allumée"],
    "temperature": ["Quelle température fait-il ?", "Lis le thermomètre", "Mesure la température", "Combien de degrés ?", "Affiche les degrés", "Donne la température", "Il fait combien de degrés ?", "Indique la mesure thermique", "Que dit le thermomètre ?", "Est-ce chaud ou froid ici ?", "Combien de degrés dans la pièce ?", "Je veux la valeur du thermomètre"],
    "minuteur": ["Lance un minuteur", "Mets un compte à rebours", "Démarre le chronomètre", "Compte cinq minutes", "Règle une minuterie", "Décompte dix secondes", "Je veux un compte à rebours", "Peux-tu lancer le minuteur ?", "Fais un décompte", "Préviens-moi dans deux minutes", "Démarre une minuterie", "Chronomètre le temps qui passe"],
    "memoire": ["Rappelle mon souvenir", "Que sais-tu de moi ?", "Retrouve cette note", "Lis mes souvenirs", "Je veux retrouver une information", "Cherche dans ma mémoire", "Rappelle ce que j'ai noté", "Retrouve mon ancienne note", "Qu'avais-je mémorisé ?", "Consulte mes souvenirs", "Je cherche une note précédente", "Te souviens-tu de mes notes ?"],
}
LABELS=tuple(FIXTURE)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def cosine_pair(a,b):
    # Derivative of mean(1 - cos), through BOTH branches. Reject zero norm.
    a,b=np.asarray(a),np.asarray(b)
    if a.shape!=b.shape or a.ndim!=2:raise ValueError("invalid paired embeddings")
    na=np.linalg.norm(a,axis=1,keepdims=True);nb=np.linalg.norm(b,axis=1,keepdims=True)
    if np.any(na<=1e-8) or np.any(nb<=1e-8) or not np.isfinite(na+nb).all():raise ValueError("collapsed or nonfinite embeddings")
    u=a/na;v=b/nb;c=(u*v).sum(axis=1,keepdims=True)
    return float((1-c).mean()),(c*u-v)/na/len(a),(c*v-u)/nb/len(a)

def last(P,ids,idx,cfg):
    return tr.forward(P,ids,*cfg,want_cache=True)[1][np.arange(len(ids)),idx]
def auxiliary(P,ids,idx,other,jdx,cfg,weight):
    a=last(P,ids,idx,cfg);b=last(P,other,jdx,cfg)
    loss,ga,gb=cosine_pair(a,b)
    def branch(inputs,ix,g):
        def obj(h):
            grad=np.zeros_like(h);grad[np.arange(len(h)),ix]=weight*g
            return 0.,grad
        return tr.loss_and_grad(P,inputs,np.zeros_like(inputs),*cfg,language_weight=0.,hidden_objective=obj)[1]
    g1=branch(ids,idx,ga);g2=branch(other,jdx,gb)
    return weight*loss,{k:g1[k]+g2[k] for k in g1}

def pad(items,T):
    if any(not 0<len(x)<=T for x in items):raise ValueError("invalid view length")
    return np.array([x+[0]*(T-len(x)) for x in items],np.int64),np.array([len(x)-1 for x in items])
def data(tok,T,start,end):
    rows=[(txt,label) for label,phrases in FIXTURE.items() for txt in phrases[start:end]]
    seq=[];mask=[];query=[];answers=[]
    for txt,label in rows:
        prompt=bpe.encode("Demande : "+txt+"\nCategorie :",tok)
        answer=bpe.encode(" "+label,tok)
        ids=prompt+answer
        if len(ids)>T+1:raise ValueError("fixture too long")
        m=np.zeros(T,np.float32);m[len(prompt)-1:len(ids)-1]=1.
        seq.append(ids+[0]*(T+1-len(ids)));mask.append(m)
        query.append(prompt);answers.append(bpe.encode(" "+label,tok))
    x,ix=pad(query,T);y,iy=pad(answers,T)
    return np.array(seq,np.int64),np.array(mask),x,ix,y,iy,[LABELS.index(label) for _,label in rows]
def scores(P,D,cfg,tok):
    seq,mask,x,ix,y,iy,labels=D
    z=at.logs(tr.forward(P,seq[:,:-1],*cfg))
    l=-np.take_along_axis(z,seq[:,1:,None],axis=-1)[...,0]
    h=last(P,x,ix,cfg)
    lp,li=pad([bpe.encode(" "+label,tok) for label in LABELS],cfg[0])
    targets=last(P,lp,li,cfg)
    hn=h/np.maximum(np.linalg.norm(h,axis=1,keepdims=True),1e-8);tn=targets/np.maximum(np.linalg.norm(targets,axis=1,keepdims=True),1e-8)
    sim=hn@tn.T
    centered=hn-hn.mean(0);s=np.linalg.svd(centered,compute_uv=False)**2
    pr=float(s.sum()**2/max(np.sum(s*s),1e-20))
    return dict(response_nll=float((l*mask).sum()/mask.sum()),response_top1=float(((z.argmax(-1)==seq[:,1:])*mask).sum()/mask.sum()),nearest_label=float(np.mean(sim.argmax(1)==labels)),pair_cos=float(np.mean(sim[np.arange(len(labels)),labels])),effective_rank=pr,rows=len(labels))

def opt(parent,teacher,profile,train,replay,cfg,steps,seed,weight,task_weight=.5,lr=2e-4):
    P={k:v.copy() for k,v in parent.items()};m={k:np.zeros_like(P[k]) for k in profile};v={k:np.zeros_like(P[k]) for k in profile}
    rng=np.random.default_rng(seed);seq,mask,x,ix,y,iy,_=train
    trace=[]
    for step in range(1,steps+1):
        ids=rng.integers(len(seq),size=4);r=replay[rng.integers(len(replay),size=4)]
        Q=mixed.quantize(P,profile)
        task,g=tr.loss_and_grad(Q,seq[ids,:-1],seq[ids,1:],*cfg,target_mask=mask[ids])
        q=at.probs(tr.forward(teacher,r[:,:-1],*cfg))
        kd,rg=tr.loss_and_grad(Q,r[:,:-1],r[:,1:],*cfg,teacher_probs=q,kd_weight=.5)
        for k in g:g[k]=task_weight*g[k]+(1-task_weight)*rg[k]
        j=0.
        if weight:
            j,jg=auxiliary(Q,x[ids],ix[ids],y[ids],iy[ids],cfg,weight)
            for k in g:g[k]+=jg[k]
        if not np.isfinite(task_weight*task+(1-task_weight)*kd+j) or any(not np.isfinite(g[k]).all() for k in profile):raise ValueError("nonfinite training")
        clip=min(1.,1./max(1e-12,math.sqrt(sum(float(np.sum(g[k]**2)) for k in profile))))
        for k in profile:
            grad=clip*g[k];m[k]=.9*m[k]+.1*grad;v[k]=.999*v[k]+.001*grad**2
            P[k]-=lr*(m[k]/(1-.9**step))/(np.sqrt(v[k]/(1-.999**step))+1e-8)
        trace.append(dict(step=step,task=task,replay=kd,jepa=j))
    return P,trace

def run(args):
    source,dim,teacher,matrices,total=legacy.read_header();cfg=tuple(dim[k] for k in ("T","D","L","H","F"));T=cfg[0]
    profiles={v[0]:(3,32) for v in matrices.values()}
    with np.load(args.master,allow_pickle=False) as f:parent={k:f[k] for k in f.files}
    if set(parent)!=set(teacher) or any(parent[k].shape!=teacher[k].shape or not np.isfinite(parent[k]).all() or (k not in profiles and not np.array_equal(parent[k],teacher[k])) for k in teacher):raise ValueError("invalid parent master")
    vector_bytes=total-sum(q.nbytes+sc.nbytes for _,_,q,sc in matrices.values())
    args.out.mkdir(parents=True,exist_ok=True)
    h=args.out/"parent_check.h"
    parent_q,payload=mixed.export(parent,profiles,source,matrices,vector_bytes,h)
    if sha(h)!=args.parent_header_sha256:raise ValueError("parent header digest mismatch")
    stories,corpus_sha=cf.load_full();tok=bpe.train_bpe(stories[:900],dim["VOCAB"])
    assert bpe.encode("Le petit chat",tok)==[527,374,795]
    train,dev,audit=[data(tok,T,*z) for z in [(0,6),(6,9),(9,12)]]
    replay=at.chunks(stories[:760],tok,T);anchor=at.chunks(stories[840:900],tok,T)
    rng=np.random.default_rng(42);anchor=anchor[rng.choice(len(anchor),64,replace=False)]
    base_a=at.metrics({"p":parent_q},teacher,anchor,cfg)["p"]
    baseline=dict(dev=scores(parent_q,dev,cfg,tok),audit=scores(parent_q,audit,cfg,tok),anchor=base_a)
    final={"parent":baseline,"payload_bytes":payload,"parent_header_sha256":sha(h),"source_header_sha256":sha(legacy.HEADER),"corpus_sha256":corpus_sha,"steps":args.steps,"seed":args.seed,"task_weight":args.task_weight,"lr":args.lr,"jepa_weight":args.jepa_weight,"arms":{},"scope":"synthetic label templates split; anchor seen by original Q8; not independent language benchmark; same batches and optimizer steps, extra JEPA passes"}
    # Gate chosen before running: task dev NLL improvement and small permitted anchor drift.
    for name,w in [("ce_kd",0.),("ce_kd_jepa",args.jepa_weight)]:
        start=time.monotonic();P,trace=opt(parent,teacher,profiles,train,replay,cfg,args.steps,args.seed,w,args.task_weight,args.lr)
        Q=mixed.quantize(P,profiles)
        d=scores(Q,dev,cfg,tok);a=at.metrics({"p":Q},teacher,anchor,cfg)["p"]
        gate=d["response_nll"]<baseline["dev"]["response_nll"]-.001 and a["nll"]<=base_a["nll"]+.02 and a["top1"]>=base_a["top1"]-.005 and d["effective_rank"]>=.5*baseline["dev"]["effective_rank"]
        # audit only after gate decision; report all arms, never deploy automatically.
        result=dict(weight=w,dev=d,anchor=a,gate=bool(gate),audit=scores(Q,audit,cfg,tok),seconds=time.monotonic()-start,trace=trace)
        final["arms"][name]=result
        print(name,json.dumps({k:v for k,v in result.items() if k!="trace"}),flush=True)
    (args.out/"results.json").write_text(json.dumps(final,indent=2,allow_nan=False)+"\n")
    h.unlink()
    return final
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--master",type=Path,required=True);p.add_argument("--parent-header-sha256",required=True);p.add_argument("--out",type=Path,required=True);p.add_argument("--steps",type=int,default=16);p.add_argument("--seed",type=int,default=42);p.add_argument("--task-weight",type=float,default=.5);p.add_argument("--lr",type=float,default=2e-4);p.add_argument("--jepa-weight",type=float,default=.5);a=p.parse_args()
    if not 1<=a.steps<=128:p.error("bounded steps 1..128")
    if not 0<a.task_weight<=1 or not 0<a.lr<=.001 or not 0<=a.jepa_weight<=2:p.error("invalid objective weights or learning rate")
    run(a)
