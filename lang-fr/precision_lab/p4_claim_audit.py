"""Frozen post-publication claim audit. No tuning on audit data.
Separate semantic route labels, exact protocol, context coverage, and C parity.
All execution is local, with bounded synthetic arithmetic and random tensors.
"""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
os.environ.setdefault("OMP_NUM_THREADS","1")
import argparse,ctypes as C,hashlib,json,tempfile,statistics
from pathlib import Path
import numpy as np
import bpe,jepa_encoder as j
from . import p4_algo_generalize as g,p4_algo_train as base,pmax_lab as p,sigreg_lab as s,p4_encoder_bench as cb,p4_split_bench as split

SEED=2026121807
KNOWN=("plus","moins","fois","minimum","maximum","xor")
# These are human-authored explicit operations; no inferred labels from model.
# Phrasing for XOR uses two words; exclusif is already in train, disclose this.
NOVEL=("additionne","retranche","multipliez","le plus petit","le plus grand","ou exclusif")
SEEN_FORMS=("{a} {o} {b}, reste 4","svp {o} {a} puis {b} m4","mod 4: {a} {o} {b}","reste de {a} {o} {b} par 4")
NOVEL_FORMS=(
 ("additionne {a} et {b}, mod 4","total de {a} et {b} mod 4"),
 ("retranche {b} de {a}, mod 4","ecart signe {a} - {b}, mod 4"),
 ("multipliez {a} par {b}, mod 4","multiplication de {a} par {b} m4"),
 ("le plus petit de {a} et {b} m4","choisis le moindre de {a} et {b} m4"),
 ("le plus grand de {a} et {b} m4","choisis le majeur de {a} et {b} m4"),
 ("ou exclusif de {a} et {b} m4","xor bit a bit: {a},{b} mod 4"),
)
DISTRACTOR_FORMS=("pas {d}, {o} {a} {b} m4","m4 {o} {a} {b}, pas {d}","{d} non; {o} {a} {b} m4")
LONG_FORMS=("S'il te plait, donne uniquement le reste de {a} {o} {b} apres division par quatre.",
            "{a} {o} {b} modulo quatre, explique ensuite comment tu as choisi l'operation.")
OPEN_FORMS=(
 ("nonmath","quel temps fait-il dehors?"),("nonmath","raconte une histoire de robot"),
 ("nonmath","rappelle moi mon rendez-vous"),("nonmath","plus de batterie sur mon appareil"),
 ("nonmath","minimum de bruit dans la piece"),("nonmath","montre moi le maximum de lumiere"),
 ("quoted","ne calcule pas {a} {o} {b} m4"),("quoted","ecris seulement le mot {o}"),
 ("quoted","exemple: {a} {o} {b} m4"),
 ("wrong_mod","{a} {o} {b} modulo 7"),("wrong_mod","m5 {o} {a} {b}"),
 ("no_mod","combien font {a} {o} {b}?"),
 ("bad_operand","m4 {o} -{a} {b}"),("bad_operand","m4 {o} {a}.5 {b}"),
 ("extra_operand","m4 {o} {a} {b} 6"),("multiop","m4 {a} {o} {b} plus 1"),
 ("unsupported","m4 divide {a} {b}"),("unsupported","m4 puissance {a} {b}"),
 ("ambiguous","m4 {a} {o} ou {d} {b}"),("ambiguous","m4 {o} {a} ou {b}?"),
)
def answer(o,a,b):
    # Independent reference, modulo by floor rather than C remainder.
    v=[a+b,a-b,a*b,min(a,b),max(a,b),sum(((a>>i)&1 != (b>>i)&1)<<i for i in range(7))][o]
    return v-4*(v//4)
def build_audit():
    rng=np.random.default_rng(SEED);values=list(range(24,68))+list(range(92,100));rows=[]
    def add(f,text,o,a,b):
        rows.append(dict(family=f,text=text,op=o,a=a,b=b,answer=answer(o,a,b) if o>=0 else None))
    for op,k in enumerate(KNOWN):
        for i in range(96):
            a,b=map(int,rng.choice(values,2,replace=False));alt=KNOWN[(op+1+i%5)%6]
            # Balance operations; interleave independently sampled operand pairs.
            add("new_known",SEEN_FORMS[i%len(SEEN_FORMS)].format(a=a,b=b,o=k),op,a,b)
            add("new_paraphrase",NOVEL_FORMS[op][i%2].format(a=a,b=b),op,a,b)
            add("distractor",DISTRACTOR_FORMS[i%len(DISTRACTOR_FORMS)].format(a=a,b=b,o=k,d=alt),op,a,b)
            if i<32:add("long",LONG_FORMS[i%2].format(a=a,b=b,o=k),op,a,b)
        for tag,form in OPEN_FORMS:
            for i in range(12):
                a,b=map(int,rng.choice(values,2,replace=False));alt=KNOWN[(op+1+i%5)%6]
                add("open_"+tag,form.format(a=a,b=b,o=k,d=alt),-1,a,b)
    # Remove duplicates, preserve first row; labels must not contradict.
    seen={}
    for r in rows:
        if r["text"] in seen:
            if r["op"]!=seen[r["text"]]["op"]:raise ValueError("ambiguous fixture "+r["text"])
        else:seen[r["text"]]=r
    return list(seen.values())
def encode_rows(rows,tok):
    picked=[];xs=[];ps=[]
    for r in rows:
        ids=bpe.encode(r["text"],tok)
        if not 1<=len(ids)<=32:continue
        picked.append(r);xs.append(ids+[0]*(32-len(ids)));ps.append(len(ids)-1)
    return dict(text=[r["text"] for r in picked],x=np.array(xs,np.int64),pos=np.array(ps,np.int64),op=np.array([r["op"] for r in picked]),a=np.array([r["a"] for r in picked]),b=np.array([r["b"] for r in picked]),answer=np.array([r["answer"] if r["answer"] is not None else -1 for r in picked]),family=np.array([r["family"] for r in picked]))
def independent_protocol(lib):
    # New combinatorial grammar forms not simply the training template list.
    rng=np.random.default_rng(SEED+1);valid=invalid=0;bad=[];by_family={}
    aliases=("+","moins","produit","lepluspetit","leplusgrand","xorbinaire")
    prefixes=("m4","MOD4","Reste4","MODULO 4")
    forms=("{m}:\t{o}\t{a}, {b}?", "{a}\t{o}\t{b}\t{m}", "{m} {o} de {a} et {b}", "{a} et {b}: {o} {m}?", "{m} {o} {a}\t{b}")
    def check(f,text,want):
        nonlocal valid,invalid
        got=g.strict_parse(lib,text)
        counter=by_family.setdefault(f,dict(total=0,passed=0));counter["total"]+=1
        if want is not None:valid+=1
        else:invalid+=1
        if got==want:counter["passed"]+=1
        elif len(bad)<30:bad.append(dict(family=f,text=repr(text),expected=want,actual=got))
    for i in range(12000):
        a,b,o=map(int,(rng.integers(100),rng.integers(100),rng.integers(6)))
        w=aliases[o]; want=(o,a,b,answer(o,a,b));q=forms[i%len(forms)].format(m=prefixes[i%4],o=w,a=f"{a:02d}" if i%2 else str(a),b=str(b))
        check("valid",(" \t" if i%3==0 else "")+q+(" " if i%5==0 else ""),want)
        # Input class is explicitly invalid independently of how parser handles it.
        q0=f"m4: {w} {a},{b}"
        variants={"wrong_mod":f"modulo 6 {w} {a} {b}","negative":f"m4: {w} -{a},{b}","extra":q0+" 0","second_command":q0+" m4 plus 1 1","decimal":f"m4: {w} {a}.1,{b}","unicode":q0+" é","no_mod":f"{w} {a},{b}","negation":"ne calcule pas "+q0}
        f=tuple(variants)[i%len(variants)];check(f,variants[f],None)
    q="m4: plus 98,99";n=len(q)
    for k in (n,95,96,97,128):
        check("byte_boundary",q+" "*(k-n),(0,98,99,1) if k<=96 else None)
    for q in (b"",b"\x00",b"m4 plus 1 2\x00",b"m4 plus 1 2\r",b"m4 plus 1 2\n",b"m4 plus 1 2\xff"):
        check("raw",q,None)
    return dict(valid=valid,invalid=invalid,passed=sum(v["passed"] for v in by_family.values()),by_family=by_family,failures=bad)
def parser_natural(lib,rows):
    groups={}
    for r in rows:
        q=groups.setdefault(r["family"],dict(total=0,accepted=0,correct=0,wrong=0))
        q["total"]+=1;got=g.strict_parse(lib,r["text"])
        if got is not None:
            q["accepted"]+=1
            if r["op"]>=0 and got==(r["op"],r["a"],r["b"],r["answer"]):q["correct"]+=1
            else:q["wrong"]+=1
    return groups
def classify(x,D,H,t,total):
    prob=g.probs(x,H);pred=prob.argmax(1);conf=prob.max(1);res={}
    for k,n in total.items():
        m=D["family"]==k;pos=D["op"][m]>=0;accept=conf[m]>=t;correct=(pred[m]==D["op"][m])&pos
        res[k]=dict(total=n,eligible=int(m.sum()),accepted=int(accept.sum()),correct=int(correct.sum()),correct_accepted=int((correct&accept).sum()),incorrect_accepted=int((~correct&accept).sum()),mean_confidence=float(conf[m].mean()) if m.any() else None,max_confidence=float(conf[m].max()) if m.any() else None)
    return res
def same_hash(P):
    h=hashlib.sha256()
    for k in sorted(P):h.update(k.encode());h.update(P[k].tobytes())
    return h.hexdigest()
def compare_pair(full,wire,ids,cfg):
    x=full.forward(ids);y=j.encode(full.ref,np.asarray(ids)[None,:].astype(np.int64),*cfg)[0]
    z=full.forward(ids,split=True);w=wire.forward(ids)
    pred=full.predict(x);wp=wire.predict(w)
    r=dict(parity=float(np.max(abs(x-y))),split_exact=bool(np.array_equal(x,z)),wire_delta=float(np.max(abs(x-w))),predict_delta=float(np.max(abs(pred-wp))),prefix=float(np.max(abs(full.forward(ids[:max(1,len(ids)//2)])-x[:max(1,len(ids)//2)]))))
    return r
def c_random(lib):
    rng=np.random.default_rng(SEED+4);rows=[]
    for cfg in ((11,6,1,3),(13,15,3,3),(37,32,2,8),(33,48,4,6),(5,1,1,1)):
        T,d,L,H=cfg;V=19
        P=j.init_params(V,T,d,L,H,seed=int(rng.integers(10000)));W=p.pred_init(d)
        for bits in (2,3):
            full=cb.Packed(P,W,bits,cfg,lib);wire=split.Wire(P,W,bits,cfg,lib)
            for i in range(12):
                n=int(rng.integers(1,T+1));ids=rng.integers(0,V,n,dtype=np.uint16)
                if i%4==0:ids[:]=V-1
                r=compare_pair(full,wire,ids,cfg);rows.append(dict(cfg=cfg,bits=bits,n=n,**r))
    return dict(cases=len(rows),max_parity=max(r["parity"] for r in rows),max_prefix=max(r["prefix"] for r in rows),exact_split=sum(r["split_exact"] for r in rows),max_wire=max(r["wire_delta"] for r in rows),max_predict=max(r["predict_delta"] for r in rows),rows=rows)
def new_windows(tok,V):
    rng=np.random.default_rng(SEED+7)
    subjects=("Maya","Lina","robot","capteur","voisin","livreur","chien","bus")
    verbs=("observe","entend","avance","mesure","attend","tourne","cherche","repare")
    ends=("pres du portail","dans la chambre","vers le quai","au fond du jardin","contre un mur","sur une table")
    rows=[]
    for i in range(64):
        sentence=f"Numero {100+i}: {subjects[i%8]} {verbs[(i//8)%8]} {ends[i%6]}. Le signal change puis revient."
        ids=bpe.encode(sentence,tok)
        if len(ids)<32:raise ValueError("short window")
        rows.append(ids[:32])
    x=np.array(rows,np.int64)
    assert len({tuple(r) for r in x})==64
    return dict(narrative=x,random_tokens=rng.integers(0,V,size=(64,32),dtype=np.int64))
def run(out,fixture,seeds):
    story,dev,prior,mid,digest,tok=s.fresh_data(True);cfg=(32,64,2,4)
    content=Path(fixture).read_bytes();rows=json.loads(content);audit=encode_rows(rows,tok);total={}
    for r in rows:total[r["family"]]=total.get(r["family"],0)+1
    T=g.make_data(tok,0,16,(0,1),101,144,"symbol");V=g.make_data(tok,0,16,range(8),102,288);D=g.make_data(tok,16,24,(8,9),103,128)
    A=g.make_data(tok,68,80,(10,11,12,13),104,216);B=g.make_data(tok,80,92,(14,15),105,216,"novel")
    prev=set(sum([z["text"] for z in (T,V,D,A,B)],[]));assert not (prev&set(r["text"] for r in rows))
    windows=new_windows(tok,mid);known=set(map(tuple,story))|set(map(tuple,dev))|set(map(tuple,prior))
    assert all(not known&set(map(tuple,v)) for v in windows.values())
    output=dict(fixture_sha256=hashlib.sha256(content).hexdigest(),corpus_sha256=digest,seed_list=seeds,totals=total,eligible={k:int((audit["family"]==k).sum()) for k in total},rows=[],encoder=[],lexical=[],claims_note="Audit labels created before rerun; training/selection unchanged. Route not execution; all OOD open set expected abstention. Novel synthetic narratives and random tokens are not semantic understanding tests.")
    # Lexical-only baseline same optimizer, same selected validation thresholds, same eligible input.
    xl,xd,xa=g.lex(V["text"]),g.lex(D["text"]),g.lex(audit["text"])
    with tempfile.TemporaryDirectory() as tmp:
        parser=g.protocol_library(Path(tmp)/"algo.so");output["parser"]=independent_protocol(parser);output["parser_natural"]=parser_natural(parser,rows)
        lib,_=cb.build(tmp);output["random_runtime"]=c_random(lib)
        for seed in seeds:
            hs=[g.fit(xl,V["op"],seed,i,256,lr)[0] for i,lr in enumerate((.015,.025,.04))]
            best,selected,greedy=g.soup(hs,xd,D)
            for name,h in (("lexical_best",hs[best]),("soup_uniform",g.average(hs)),("soup_greedy",greedy)):
                h=g.pack(h);t=g.calibrate(xd,D,h);output["lexical"].append(dict(seed=seed,method=name,threshold=t,metrics=classify(xa,audit,h,t,total),dev=g.score(xd,D,h,t)))
            ref=j.init_params(mid+1,*cfg[:2],L=cfg[2],H=cfg[3],seed=seed);pred=p.pred_init(cfg[1])
            P,Y,W,_,_=p.fit(ref,ref,pred,story,cfg,mid,seed,"shared",48,reg=.15,regularizer=s.floor60)
            for bits in (2,3):
                parent,_,w,_,_=p.fit(P,Y,W,story,cfg,mid,seed+10000,"shared",16,lr=.0002,reg=.15,bits=bits,both_quantized=True,regularizer=s.floor60)
                Q=p.mixed.quantize(parent,p.qprofile(parent,bits))
                before=(same_hash(parent),same_hash(Q),same_hash(w));d0=base.retention(parent,ref,w,dev,cfg,mid,bits,12345);b0=base.retention(ref,ref,pred,dev,cfg,mid,bits,12345)
                xt=g.inputs(Q,T,cfg,False);xv=g.inputs(Q,V,cfg,False);xdev=g.inputs(Q,D,cfg,False);xx=g.inputs(Q,audit,cfg,False)
                xvl=np.concatenate((xv,xl),1);xdl=np.concatenate((xdev,xd),1);xxl=np.concatenate((xx,xa),1)
                # Same fixed training hyperparameters and dev-only selection as previous publication.
                candidates=[("old_route",g.fit(xt,T["op"],seed,0,256,.02)[0],False),("diverse_route",g.fit(xv,V["op"],seed,0,256,.02)[0],False)]
                hs=[g.fit(xvl,V["op"],seed,i,256,lr)[0] for i,lr in enumerate((.015,.025,.04))]
                best,selected,greedy=g.soup(hs,xdl,D)
                candidates += [("lexical_best",hs[best],True),("soup_uniform",g.average(hs),True),("soup_greedy",greedy,True)]
                d1=base.retention(parent,ref,w,dev,cfg,mid,bits,12345);gate=base.guarded(d1,d0,p.gate(d1,b0))
                assert before==(same_hash(parent),same_hash(Q),same_hash(w))
                for name,h,lexical in candidates:
                    h=g.pack(h);dx=xdl if lexical else xdev;xxa=xxl if lexical else xx;t=g.calibrate(dx,D,h)
                    output["rows"].append(dict(seed=seed,bits=bits,method=name,threshold=t,dev=g.score(dx,D,h,t),gate=gate,unchanged=True,metrics=classify(xxa,audit,h,t,total),spectrum=g.spectral(h)))
                full=cb.Packed(parent,w,bits,cfg,lib);wire=split.Wire(parent,w,bits,cfg,lib)
                for name,X in windows.items():
                    # 32 examples per domain, same candidates and mask for C/full/FP16 split.
                    X=X[:32];q=cb.assess(full,ref,X,cfg,mid,12345);z=split.assessment(wire,full,ref,X,cfg,mid,12345)
                    output["encoder"].append(dict(seed=seed,bits=bits,domain=name,full=q,wire=z,delta_retrieval=z["native"]["retrieval"]-q["native"]["retrieval"]))
                print(json.dumps(dict(seed=seed,bits=bits,gate=gate["pass_all"],metrics=output["rows"][-3]["metrics"]),allow_nan=False),flush=True)
                Path(out).with_suffix(".progress.json").write_text(json.dumps(output,separators=(",",":"),allow_nan=False)+"\n")
    Path(out).write_text(json.dumps(output,separators=(",",":"),allow_nan=False)+"\n")
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--fixture",required=True);a.add_argument("--out");a.add_argument("--generate",action="store_true");a.add_argument("--seeds",type=int,nargs="+",default=[42,43,44,45,46]);v=a.parse_args()
    if v.generate:
        path=Path(v.fixture)
        if path.exists():a.error("fixture already exists; preserve freeze")
        path.write_text(json.dumps(build_audit(),ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n")
        print(hashlib.sha256(path.read_bytes()).hexdigest())
    else:
        if not v.out or not 1<=len(v.seeds)<=5 or len(set(v.seeds))!=len(v.seeds):a.error("bounded configuration")
        run(v.out,v.fixture,v.seeds)
