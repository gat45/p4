import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import tempfile,unittest,ctypes
from pathlib import Path
import numpy as np
from . import p4_algo_generalize as g,p4_algo_train as base

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.lib=g.protocol_library(Path(cls.tmp.name)/"p.so")
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def test_exact_operands_and_answer_exhaustive(self):
        for op,words in enumerate(g.ALIASES):
            for a in range(100):
                for b in range(100):
                    # Exercise both prefix and infix grammars, all known aliases distributed.
                    word=words[(a+b)%len(words)]
                    q=f"m4: {word} {a:02d},{b:02d}?" if (a+b)%2 else f"{a} {word} {b} mod4"
                    self.assertEqual(g.strict_parse(self.lib,q),(op,a,b,base.oracle(op,a,b)),q)
    def test_reviewed_aliases_exhaustive_and_independent_grammar(self):
        for op,word in enumerate(g.NOVEL):
            for a in range(100):
                for b in range(100):
                    q=(f"modulo 4: {word} de {a} et {b}?" if (a+b)%2 else f"{a} et {b}: {word} mod4")
                    self.assertEqual(g.strict_parse(self.lib,q),(op,a,b,base.oracle(op,a,b)),q)
    def test_malformed_mutations_reject(self):
        rng=np.random.default_rng(20261218)
        for _ in range(5000):
            a,b,o=map(int,[rng.integers(100),rng.integers(100),rng.integers(6)])
            w=g.ALIASES[o][0]
            valid=f"m4: {w} {a},{b}?"
            self.assertEqual(g.strict_parse(self.lib,valid),(o,a,b,base.oracle(o,a,b)))
            for invalid in (valid+"!",valid+" 99",valid.replace("m4:","m5:"),valid.replace(",",",,")):
                self.assertIsNone(g.strict_parse(self.lib,invalid),invalid)
    def test_reject_ambiguous_and_invalid(self):
        bad=("m4 -3 2","m4 3 -2","m4 3-2","m4 1+2","m4 + 3 -2","m4 10 + 3 plus 9","m4 plus 100 2","m4 plus 001 2","m4 plus 1","m4 plus 1 2 3","m4 + 1,2,3","m4 plus 1 2? autre","modulo 5 plus 1 2","m4 plus 12min 2","m4plus 1 2","sans modulo plus 1 2","1 plus 2","m4 disjonction 1 2","m4 inferieur 1 2","m4 superieur 1 2","m4 plus 2.5 3","m4 plus 1 2\n","m4 plus 1 2\x00","m4 plus 1 2💡","m4 "+("x"*100),"",b"\xff",b"m4 plus 1 2\x00ignored")
        for q in bad:self.assertIsNone(g.strict_parse(self.lib,q),q)
        self.assertIsNone(g.strict_parse(self.lib,"modulo 4 m4 plus 1 2"))
        self.assertEqual(g.strict_parse(self.lib,"MODULO 4: 01 moins 02?"),(1,1,2,3))
        self.assertEqual(g.strict_parse(self.lib,"  M4\tXOR 6 3 "),(5,6,3,1))
        self.assertEqual(g.strict_parse(self.lib,"max 3 8 modulo 4"),(4,3,8,0))
        self.assertEqual(g.strict_parse(self.lib,"m4 addition de 7 et 3"),(0,7,3,2))
        self.assertEqual(g.strict_parse(self.lib,"8 et 3: soustraction mod4"),(1,8,3,1))
        out=ctypes.c_int(-99)
        self.assertNotEqual(self.lib.p4_algo_execute(None,0,ctypes.byref(out)),0)
        self.assertEqual(out.value,-99)
    def test_average_same_initialization(self):
        x=g.initial(12,42); y={k:v+1 for k,v in x.items()}
        s=g.average([x,y]);self.assertTrue(all(np.allclose(s[k],x[k]+.5,atol=1e-7) for k in x))
        with self.assertRaises(ValueError):g.average([x,g.initial(13,42)])
        with self.assertRaises(ValueError):g.average([])
    def test_calibration_rejects_bad_confidence(self):
        x=np.zeros((100,5),np.float32);h=g.initial(5,42);D=dict(op=np.arange(100)%6,a=np.arange(100),b=np.arange(100),answer=np.arange(100)%4)
        self.assertEqual(g.calibrate(x,D,h),1.01)
        self.assertEqual(g.score(x,D,h,1.01)["accepted"],0)
    def test_sosc_spectral_invariants(self):
        for W in (np.eye(6),np.arange(24).reshape(4,6),np.random.default_rng(42).normal(size=(256,6))):
            a=g.spectral({"W":W});self.assertTrue(a["defined"])
            self.assertGreaterEqual(a["r_eff_norm"]+1e-12,a["aw"])
            self.assertAlmostEqual(a["sc"],a["p"]*a["aw"])
            self.assertTrue(1-1e-12<=a["r_eff"]<=a["p"]+1e-12)
        self.assertEqual(g.spectral({"W":np.zeros((4,6))}),{"defined":False})
    def test_generic_lex_and_route_train(self):
        text=["m4 12 plus 45","m4 67 plus 89","m4 12 moins 45"]
        x=g.lex(text)
        self.assertTrue(np.array_equal(x[0],x[1]));self.assertFalse(np.array_equal(x[0],x[2]))
        h,trace=g.fit(x,np.array([0,0,1]),42,0,16,.02);self.assertEqual(len(trace),16)
        self.assertTrue(all(np.isfinite(v).all() for v in g.pack(h).values()))
if __name__=="__main__":unittest.main(verbosity=2)
