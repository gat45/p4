import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import hashlib,json,tempfile,unittest
from pathlib import Path
import numpy as np
from . import p4_claim_audit as a,p4_algo_train as base,p4_algo_generalize as g,p4_encoder_bench as cb,sigreg_lab as s

class Tests(unittest.TestCase):
    def test_independent_integer_reference(self):
        for op in range(6):
            for x in range(100):
                for y in range(100):
                    self.assertEqual(a.answer(op,x,y),base.oracle(op,x,y))
    def test_frozen_fixture_identical_and_disjoint(self):
        rows=a.build_audit();raw=(json.dumps(rows,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n").encode()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),"44c34bf2549da2f299f4659d6c1b2abc20d56250bc03dc74630beae1ae7565d5")
        self.assertEqual(len(rows),2856);self.assertEqual(len({r["text"] for r in rows}),len(rows))
        _,_,_,_,_,tok=s.fresh_data(True)
        old=[g.make_data(tok,0,16,(0,1),101,144,"symbol"),g.make_data(tok,0,16,range(8),102,288),g.make_data(tok,16,24,(8,9),103,128),g.make_data(tok,68,80,(10,11,12,13),104,216),g.make_data(tok,80,92,(14,15),105,216,"novel")]
        self.assertFalse(set(r["text"] for r in rows)&set(x for d in old for x in d["text"]))
        self.assertTrue(all(r["op"]<0 or (r["a"]>=24 and r["b"]>=24 and r["a"]!=r["b"]) for r in rows))
    def test_protocol_new_cases(self):
        with tempfile.TemporaryDirectory() as t:
            lib=g.protocol_library(Path(t)/"a.so");r=a.independent_protocol(lib)
            self.assertEqual(r["passed"],24011);self.assertEqual(r["failures"],[])
    def test_c_random_dimensions(self):
        with tempfile.TemporaryDirectory() as t:
            lib,_=cb.build(t);r=a.c_random(lib)
            self.assertEqual(r["exact_split"],120);self.assertLess(r["max_parity"],2e-4);self.assertEqual(r["max_prefix"],0.)
    def test_abstention_denominators(self):
        D=dict(op=np.array([0,-1]),family=np.array(["valid","open"]))
        H=dict(W=np.zeros((1,6),np.float32),b=np.array([10,0,0,0,0,0],np.float32))
        r=a.classify(np.zeros((2,1),np.float32),D,H,.9,{"valid":2,"open":1})
        self.assertEqual(r["valid"]["total"],2);self.assertEqual(r["valid"]["eligible"],1)
        self.assertEqual(r["valid"]["correct_accepted"],1);self.assertEqual(r["open"]["incorrect_accepted"],1)
    def test_domains_disjoint(self):
        train,dev,prior,mid,_,tok=s.fresh_data(True);w=a.new_windows(tok,mid)
        known=set(map(tuple,train))|set(map(tuple,dev))|set(map(tuple,prior))
        for z in w.values():self.assertEqual(len(z),64);self.assertFalse(known&set(map(tuple,z)))
if __name__=="__main__":unittest.main(verbosity=2)
