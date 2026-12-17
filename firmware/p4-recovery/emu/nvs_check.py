"""WSL2 ESP-EMU: shared NVS sentinel, two cold boots of actual Meck."""
import tempfile
from pathlib import Path
import subprocess as sp
import sys
import hashlib

factory,app,shared=map(Path,sys.argv[1:4])
image=bytearray(factory.read_bytes())
guest=app.read_bytes()
sentinel=shared.read_bytes()
assert factory.suffix=='.virtual' and len(image)==0x1000000
assert len(sentinel)==0x6000 and b'default-only' in sentinel
assert guest[-32:]==hashlib.sha256(guest[:-32]).digest()
assert guest[-32:].hex().encode() in image[0x20000:0x1a0000]
assert b'Meck NVS mesh_nvs' in guest
image[0x9000:0xf000]=sentinel
image[0x1a0000:0x1a0000+len(guest)]=guest
mesh=slice(0xf20000,0xf30000)
assert image[mesh]==b'\xff'*65536
with tempfile.TemporaryDirectory(dir=factory.parent) as tmp:
    path=Path(tmp)/'nvs.virtual'
    path.write_bytes(image)
    for i in range(2):
        ef=Path(tmp)/f'{i}.efuse'
        sp.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],
               stdout=sp.DEVNULL,check=True)
        args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
              '--psram-size','32M','--net','user','--firmware',path,'--timeout','250s',
              '--i2c-dev','0:0x20,fill=0','--i2c-dev','0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20',
              '--save-state','--inject-on','Returned from app_main','--inject',r'boot\n',
              '--exit-on','MeckUI: home screen loaded']
        markers=['R2: recovery entered','R2: ticket consumed','Meck WDT armed','Meck NVS mesh_nvs init=0','MeckUI: home screen loaded']
        lines=[]
        with sp.Popen(args,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT) as proc:
            for raw in proc.stdout:
                line=raw.decode(errors='replace').strip()
                if 'cli::' not in line and any(m in line for m in markers+['assert failed','panic','Meck NVS']):
                    lines.append(line)
                    print(line,flush=True)
        log='\n'.join(lines)
        assert proc.returncode==0 and all(m in log for m in markers)
        data=path.read_bytes()
        assert len(data)==len(image) and data[0x9000:0xf000]==sentinel
        assert data[mesh]!=image[mesh] and b'default-only' not in data[mesh]
        print('PASS cold boot',i+1,'shared unchanged, mesh_nvs SHA256',hashlib.sha256(data[mesh]).hexdigest(),flush=True)
