import hashlib,json,tempfile,unittest
from pathlib import Path
import numpy as np
import bpe,transformer as tr
from . import mixed,soup_bridge,checkpoint,auto_train as a

class Tests(unittest.TestCase):
    def test_gradients_affine_norm_and_kd_mask(self):
        P=tr.init_params(19,5,d=8,L=1,H=2,F=12,seed=8)
        rng=np.random.default_rng(42)
        for k in P:
            if "ln" in k:P[k]+=(rng.normal(size=P[k].shape)*.2).astype(np.float32)
        x=np.array([[1,2,3,4],[5,6,7,8]]);y=np.array([[2,3,4,5],[6,7,8,9]])
        cfg=(5,8,1,2,12)
        q=a.probs(tr.forward(P,x,*cfg))
        mask=np.array([[1,0,1,1],[1,1,0,0]],np.float32)
        for kwargs in ({},{"teacher_probs":q,"kd_weight":.5,"target_mask":mask}):
            _,g=tr.loss_and_grad(P,x,y,*cfg,**kwargs)
            for k in ['ln1g_0','ln1b_0','ln2g_0','ln2b_0','Wq_0','W1_0','wte']:
                v=P[k];d=rng.normal(size=v.shape).astype(np.float32);d/=np.linalg.norm(d);eps=.002
                P[k]=v+eps*d;plus=tr.loss_and_grad(P,x,y,*cfg,**kwargs)[0]
                P[k]=v-eps*d;minus=tr.loss_and_grad(P,x,y,*cfg,**kwargs)[0];P[k]=v
                self.assertLess(abs(float(np.sum(g[k]*d))-(plus-minus)/(2*eps)),.0005,k)
        with self.assertRaises(ValueError):tr.loss_and_grad(P,x,y,*cfg,target_mask=np.zeros_like(x))
        with self.assertRaises(ValueError):tr.loss_and_grad(P,x,y,*cfg,teacher_probs=np.zeros_like(q),kd_weight=.5)
    def test_group_pack_and_budget(self):
        rng=np.random.default_rng(9);w=rng.normal(size=(5,7)).astype(np.float32)
        for b in (2,3,4):
            q,c,s=mixed.quant_group(w,b,8)
            self.assertEqual(len(c),35);self.assertEqual(len(s),5);self.assertTrue(np.isfinite(q).all())
            self.assertTrue(np.all(np.abs(c)<=2**(b-1)-1))
            self.assertEqual(mixed.payload({"x":w},{"x":(b,8)},3),3+(35*b+7)//8+10)
        z,q,s=mixed.quant_group(np.zeros((2,3),np.float32),3,4)
        self.assertTrue(np.all(z==0))
        with self.assertRaises(ValueError):mixed.quant_group(np.array([[np.nan]]),3,8)
    def test_accept_rollback_gate(self):
        p={"nll":3.,"top1":.3,"kl":.2}
        good={"nll":2.95,"top1":.3,"kl":.19}
        self.assertTrue(a.accept(p,good,p,good))
        self.assertFalse(a.accept(p,{**good,"top1":.28},p,good))
        self.assertFalse(a.accept(p,good,p,{**good,"nll":3.02}))
        self.assertFalse(a.accept(p,{**good,"kl":.24},p,good))
        self.assertFalse(a.accept(p,{**good,"nll":float("nan")},p,good))
    def test_soup_import_and_training_mask(self):
        tok=bpe.train_bpe(["bonjour salut oui Paris"]*4,260)
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"rows.jsonl";m=Path(td)/"review.json"
            def write(rows,approved=True):
                raw="\n".join(json.dumps(r,ensure_ascii=False) for r in rows).encode()
                p.write_bytes(raw);m.write_text(json.dumps({"approved":approved,"reviewer":"fixture","source":"synthetic SOUP format","split":"train","sha256":hashlib.sha256(raw).hexdigest()}))
            rows=[{"instruction":"bonjour","input":"","output":"salut"},{"messages":[{"role":"user","content":"Paris"},{"role":"assistant","content":"oui"}]}]
            write(rows)
            x,mask,meta=soup_bridge.ingest(p,m,tok,64)
            self.assertEqual(x.shape,(2,65));self.assertEqual(mask.shape,(2,64));self.assertEqual(meta["rows"],2)
            for row,ms,answer in zip(x,mask,["salut","oui"]):
                self.assertEqual(bpe.decode(row[1:][ms.astype(bool)].tolist(),tok),answer)
            with self.assertRaises(ValueError):soup_bridge.ingest(p,m,tok,64,blocked=["bonjour"])
            p.write_bytes(p.read_bytes()+b"\n")
            with self.assertRaises(ValueError):soup_bridge.ingest(p,m,tok,64)
            write(rows,False)
            with self.assertRaises(ValueError):soup_bridge.ingest(p,m,tok,64)
            write([rows[0],rows[0]])
            with self.assertRaises(ValueError):soup_bridge.ingest(p,m,tok,64)
            write([{"messages":[{"role":"assistant","content":"aaa"},{"role":"user","content":"bbb"}]}])
            with self.assertRaises(ValueError):soup_bridge.ingest(p,m,tok,64)
            write([{"instruction":"a"*1000,"output":"b"}])
            with self.assertRaises(ValueError):soup_bridge.ingest(p,m,tok,64)
    def test_checkpoint_round_budget_integrity_and_frozen_vectors(self):
        base={"m":np.ones((2,3),np.float32),"b":np.ones(3,np.float32)}
        profile={"m":(3,4)}
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/"candidate.npz"
            checkpoint.save(p,base,profile,"src","tok",2)
            v,r=checkpoint.load(p,base,profile,"src","tok")
            self.assertEqual(r,2);self.assertTrue(np.array_equal(v["m"],base["m"]))
            with self.assertRaises(ValueError):checkpoint.load(p,base,{"m":(2,4)},"src","tok")
            checkpoint.save(p,base,profile,"src","tok",6)
            with self.assertRaises(ValueError):checkpoint.load(p,base,profile,"src","tok")
            checkpoint.save(p,{"m":base["m"],"b":base["b"]+1},profile,"src","tok",2)
            with self.assertRaises(ValueError):checkpoint.load(p,base,profile,"src","tok")
            checkpoint.save(p,base,profile,"src","tok",2)
            p.write_bytes(p.read_bytes()+b"x")
            with self.assertRaises(ValueError):checkpoint.load(p,base,profile,"src","tok")
    def test_soup_batch_is_supervised_not_teacher(self):
        P=tr.init_params(19,5,d=8,L=1,H=2,F=12,seed=8)
        profile={k:(3,8) for k,w in P.items() if w.ndim==2}
        train=np.random.default_rng(7).integers(0,19,size=(12,5))
        seq=np.array([[1,2,3,4,0]]);mask=np.array([[0,1,1,0]],np.float32)
        cfg=(5,8,1,2,12)
        batches=a.make_batches((P,profile),P,train,cfg,np.random.default_rng(3),4,4,(seq,mask))
        self.assertIsNone(batches[-1][2])
        self.assertTrue(np.all(batches[-1][1]==mask))
        Q,loss=a.update(P,profile,batches,cfg,.5)
        self.assertIsNotNone(Q)
        self.assertEqual(len(loss),4)
    def test_update_does_not_mutate_parent(self):
        P=tr.init_params(19,5,d=8,L=1,H=2,F=12,seed=8);before={k:w.copy() for k,w in P.items()}
        profile={k:(3,8) for k,w in P.items() if w.ndim==2}
        ch=np.array([[1,2,3,4,5],[6,7,8,9,10]]);cfg=(5,8,1,2,12)
        tp=a.probs(tr.forward(P,ch[:,:-1],*cfg))
        Q,loss=a.update(P,profile,[(ch,None,tp)],cfg,.5)
        self.assertIsNotNone(Q);self.assertTrue(np.isfinite(loss).all())
        self.assertTrue(all(np.array_equal(P[k],before[k]) for k in P))
        self.assertTrue(any(not np.array_equal(Q[k],P[k]) for k in profile))
        self.assertTrue(all(np.array_equal(Q[k],P[k]) for k in P if k not in profile))
if __name__=="__main__":unittest.main(verbosity=2)
