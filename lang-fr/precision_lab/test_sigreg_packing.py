import os
os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import tempfile,unittest
import numpy as np
import quant_transformer as legacy
from . import sigreg_packing as p

class Tests(unittest.TestCase):
    def test_exact_signed_and_subnormal(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=p.build(tmp)
            for bits in (2,3):
                lim=2**(bits-1)-1
                codes=np.resize(np.arange(-lim,lim+1,dtype=np.int8),67)
                packed=legacy.pack(codes,bits,lim)
                sc=np.array([.5,.03125,np.nextafter(np.float16(0),np.float16(1))],np.float16)
                expected=codes.astype(np.float32)*sc.astype(np.float32)[np.arange(67)//32]
                self.assertTrue(np.array_equal(p.decode(lib,packed,sc.view(np.uint16),bits,67),expected))
    def test_rejects_bad_code_scale_and_lengths(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib=p.build(tmp)
            c=np.zeros(4,np.uint8);s=np.array([.5],np.float16).view(np.uint16)
            for cb,sb,bits,n in [(np.full(4,255,np.uint8),s,2,16),(c[:-1],s,2,16),(c,np.array([0],np.uint16),2,16),(c,np.array([0x7c00],np.uint16),2,16),(c,np.array([0xbc00],np.uint16),2,16),(c,s,4,8)]:
                with self.assertRaises(ValueError):p.decode(lib,cb,sb,bits,n)
if __name__=="__main__":unittest.main(verbosity=2)
