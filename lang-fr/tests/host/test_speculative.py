"""Standard library runner, no pytest dependency."""
import sys,unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import bpe, speculative as s
import transformer as tr
from quant_transformer import read_header
class Tests(unittest.TestCase):
    def test_mapping(self):
        a=bpe.train_bpe(["aa"]*4,257);b=bpe.train_bpe(["bb"]*4,257)
        self.assertTrue(s.compatible(a,a,257,257))
        self.assertFalse(s.compatible(a,b,257,257))
        self.assertFalse(s.compatible(a,b,257,258))
    def test_greedy_faults_and_bounds(self):
        V,T=17,32
        def step(prefix):return (sum(prefix)*3+len(prefix)*5+1)%V
        def verify(seq):
            assert 0<len(seq)<=T
            z=np.zeros((len(seq),V))
            for i in range(len(seq)):z[i,step(seq[:i+1])]=1
            return z
        def draft(prefix,k,mode):
            if mode=="timeout":raise TimeoutError()
            if mode=="bad_shape":return []
            if mode=="bad_id":return [V]*k
            a=list(prefix);out=[]
            for i in range(k):
                nxt=step(a)
                if mode=="wrong" and i==1:nxt=(nxt+1)%V
                a.append(nxt);out.append(nxt)
            return out
        count=0
        for prompt in [[1],[2,5,7],list(range(17))+[0]*12]:
            for n in range(20):
                ref,_=s.greedy_verify(prompt,n,T,V,verify)
                for mode in ["perfect","wrong","timeout","bad_shape","bad_id"]:
                    result,_=s.greedy_verify(prompt,n,T,V,verify,lambda p,k:draft(p,k,mode))
                    self.assertEqual(ref,result)
                    self.assertEqual(len(result),min(len(prompt)+n,T));count+=1
        self.assertEqual(count,300)
        for args in [([],2,T,V),([V],2,T,V),([1],-1,T,V),([1]*33,2,T,V)]:
            with self.assertRaises(ValueError):s.greedy_verify(*args,verify)
    def test_real_teacher(self):
        _,cfg,P,_,_=read_header();V,T,d,L,H,F=(cfg[k] for k in ("VOCAB","T","D","L","H","F"))
        def verify(seq):return tr.forward(P,np.array([seq]),T,d,L,H,F)[0]
        prompt=[527,374,795]
        ref,_=s.greedy_verify(prompt,12,T,V,verify)
        result,_=s.greedy_verify(prompt,12,T,V,verify,lambda p,k:[0]*k)
        self.assertEqual(ref,result)
if __name__=="__main__":unittest.main(verbosity=2)
