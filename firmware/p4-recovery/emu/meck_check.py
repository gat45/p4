"""Check the real factory accepts Meck. Stop before guest startup."""
from pathlib import Path
import tempfile
import subprocess
import sys
import hashlib

stock,meck=map(Path,sys.argv[1:3])
assert stock.suffix=='.virtual'
image=bytearray(stock.read_bytes())
guest=meck.read_bytes()
assert len(image)==0x1000000 and len(guest)<=0xd80000
assert guest[-32:]==hashlib.sha256(guest[:-32]).digest()
assert b'p4-guest-progress' in guest and guest[-32:].hex().encode() in image[0x20000:0x1a0000]
assert b'0.2.5-tft' in image[0x20030:0x20050]
image[0x1a0000:0x1a0000+len(guest)]=guest
with tempfile.TemporaryDirectory(dir=stock.parent) as tmp:
    path=Path(tmp)/'meck.virtual'
    path.write_bytes(image)
    ef=Path(tmp)/'p4.efuse'
    subprocess.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],
                   stdout=subprocess.DEVNULL,check=True)
    stop='Loaded app from partition at offset 0x1a0000'
    args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
          '--psram-size','32M','--net','user','--firmware',path,'--timeout','45s',
          '--inject-on','Returned from app_main','--inject',r'boot\n','--exit-on',stop]
    result=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    log=result.stdout.decode(errors='replace')
    uart='\n'.join(l for l in log.splitlines() if 'cli::' not in l)
    print(*[l for l in uart.splitlines() if any(t in l for t in
          ('R2:', 'App version:', 'Loaded app', 'Boot refused','rst:'))],sep='\n')
    pos=0
    for token in ['R2: factory only','0.2.5-tft','R2: recovery entered','R2: ticket consumed, guest once',stop]:
        pos=uart.index(token,pos)+len(token)
    print('PASS Meck image selected, stopped before execution')
