import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import ctypes as C,tempfile,unittest
import numpy as np
import jepa_encoder as j
from . import p4_encoder_bench as b,pmax_lab as p,p4_split_bench as split
class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.lib,_=b.build(self.tmp.name)
        self.cfg=(7,8,2,2);self.P=j.init_params(21,*self.cfg[:2],L=2,H=2,seed=8);self.W=p.pred_init(8)
    def tearDown(self):self.tmp.cleanup()
    def test_end_to_end_and_split(self):
        for bits in (2,3):
            pack=b.Packed(self.P,self.W,bits,self.cfg,self.lib)
            for n in (1,3,7):
                x=np.arange(n,dtype=np.uint16)
                y=pack.forward(x);ref=j.encode(pack.ref,x[None,:].astype(np.int64),*self.cfg)[0]
                self.assertLess(float(np.max(abs(y-ref))),2e-5)
                self.assertTrue(np.array_equal(y,pack.forward(x,split=True)))
                self.assertLess(float(np.max(abs(pack.predict(y)-(ref@pack.pred["W"]+pack.pred["b"])))),2e-5)
    def test_bad_dims_lengths_tokens_and_reserved_codes(self):
        pack=b.Packed(self.P,self.W,3,self.cfg,self.lib);m=C.byref(pack.m)
        out=np.zeros((7,8),np.float32);x=np.arange(7,dtype=np.uint16);scratch=np.zeros(self.lib.p4_enc_workspace(m,7),np.float32)
        f=self.lib.p4_enc_forward
        self.assertNotEqual(f(m,b.address(x),7,b.address(out),out.size,b.address(scratch),scratch.size-1),0)
        self.assertNotEqual(f(m,b.address(x),7,b.address(out),out.size-1,b.address(scratch),scratch.size),0)
        x[0]=21
        self.assertNotEqual(f(m,b.address(x),7,b.address(out),out.size,b.address(scratch),scratch.size),0)
        x[0]=0
        # First packed byte contains a reserved 3-bit code.
        codes=pack.arr[0];old=codes[0];codes[0]|=7
        self.assertNotEqual(self.lib.p4_enc_validate(m),0);codes[0]=old
        self.assertEqual(self.lib.p4_enc_validate(m),0)
        pack.m.heads=3;self.assertEqual(self.lib.p4_enc_workspace(m,7),0)
        self.assertNotEqual(self.lib.p4_enc_validate(m),0)
    def test_stage_restricted_and_fp16_wire(self):
        pack=b.Packed(self.P,self.W,2,self.cfg,self.lib)
        part,data=pack.reduced({0,1})
        self.assertNotEqual(self.lib.p4_enc_validate(C.byref(part)),0)
        x=np.arange(7,dtype=np.uint16);out=np.empty((7,8),np.float32)
        self.assertEqual(self.lib.p4_enc_embed(C.byref(part),b.address(x),7,b.address(out),out.size),0)
        wire=split.Wire(self.P,self.W,2,self.cfg,self.lib)
        self.assertLess(float(np.max(abs(wire.forward(x)-pack.forward(x)))),.01)
        with self.assertRaises(ValueError):wire.forward(np.array([-65536]))
if __name__=="__main__":unittest.main(verbosity=2)
