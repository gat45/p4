"""Generate exclusively synthetic NVS test inputs with ESP-IDF's Python."""
from pathlib import Path
import struct
import subprocess as sp
import sys

generator, root = map(Path, sys.argv[1:])
root.mkdir(exist_ok=True)
contact = struct.Struct('<32s32sBB2xiiII')
records = b''.join(contact.pack(bytes([i+1])*32, f'Synthetic{i}'.encode(),
                                1, 0, 0, 0, 100+i, 0) for i in range(63))
(root/'sd.dat').write_bytes(b'MCC\0\x02\0\x01\0'+records[:contact.size])
blobs = dict(identity=bytes(range(96)), contacts=b'MCC\0\x01\x3f\0\0'+records,
             prefs=struct.pack('<ffBBB32sbB3xf', 869.525, 125., 9, 5, 12, b'SynthP4', 1, 0, 1.),
             channels=struct.pack('<4sBBBB32s32sB3x', b'MCH', 1, 1, 1, 0, b'SynthChannel', bytes(range(32)), 1))
for key, data in blobs.items():
    (root/(key+'.dat')).write_bytes(data)
for name, size in [('old', '0x6000'), ('dest', '0x10000'), ('conflict', '0x10000')]:
    rows = ['key,type,encoding,value','meshcore,namespace,,']
    if name == 'old':
        rows += [f'{k},file,binary,{k}.dat' for k in blobs]
        rows += ['prefs_v,data,u8,2','chm_purge,data,u8,1','meckui,namespace,,',
                 'home_color,data,u8,2','p4batt_cap,data,u16,850',
                 'p4batt_src,data,u8,1','foreign,namespace,,','other,data,string,default-only']
    else:
        rows += ['prefs_v,data,u8,2','local,data,string,dest-only']
        if name == 'conflict':
            rows += ['meckui,namespace,,','p4batt_cap,data,u16,999']
    (root/(name+'.csv')).write_text('\n'.join(rows)+'\n',encoding='ascii')
    sp.run([sys.executable,generator.resolve(),'generate',name+'.csv',name+'.bin',size],
           check=True,cwd=root)
