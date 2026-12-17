"""Exercise LVGL with HI8561 samples and a disposable FAT32 card under WSL2."""
import hashlib
from pathlib import Path
import subprocess as sp
import sys
import tempfile

panel,original,replacement=map(Path,sys.argv[1:4])
assert panel.suffix=='.virtual'
image=bytearray(panel.read_bytes())
old=original.read_bytes()
new=replacement.read_bytes()
assert len(image)==0x1000000 and b'TOUCH stage=' in image
assert old!=new
for b in (old,new):
    assert hashlib.sha256(b[:-32]).digest()==b[-32:] and len(b)<=0xd80000
    assert b[-32:].hex().encode() in image[0x20000:0x1a0000]
slot=0x1a0000
image[slot:slot+len(old)]=old
prefix=(len(old)-1)//65536*65536
dest='::/P4/firmware/'
name='save-'+old[-32:].hex()+'.bin'
def call(*args):
    return sp.check_output(args,stderr=sp.STDOUT)
with tempfile.TemporaryDirectory(dir=panel.parent) as tmp:
    root=Path(tmp)
    flash=root/'screen.virtual'
    flash.write_bytes(image)
    sd=root/'card.img'
    ef=root/'p4.efuse'
    call('mkfs.fat','-C','-F','32',sd,'65536')
    call('mmd','-i',sd,'::/P4',dest.rstrip('/'))
    call('mcopy','-i',sd,replacement,dest+'new.bin')
    partial=root/'partial'
    partial.write_bytes(old[:prefix])
    call('mcopy','-i',sd,partial,dest+name+'.tmp')
    call('python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef)
    cmd=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
         '--psram-size','32M','--net','user','--firmware',flash,'--sd',str(sd)+',slot=0',
         '--timeout','420s','--save-state','--i2c-dev','0:0x20,fill=0',
         '--i2c-dev','1:0x28,fill=0,reg=0x00=0x80',
         '--i2c-dev','0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20',
         '--exit-on','R2: ticket consumed, guest once']
    events=['TOUCH stage=0',f'Backup resume offset={prefix}','TOUCH SD mounted and backup resumed',
            'TOUCH stage=1','TOUCH selected new.bin','TOUCH stage=2','TOUCH short tap ignored',
            'TOUCH stage=3','TOUCH install result Image verifiee. Demarrage manuel.',
            'TOUCH stage=4','R2: ticket consumed, guest once']
    lines=[]
    with sp.Popen(cmd,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT) as proc:
        for raw in proc.stdout:
            line=raw.decode(errors='replace').strip()
            if 'cli::' in line:
                continue
            if any(k in line for k in ['TOUCH','R2:', 'EMU ONLY','Backup resume','assert failed',
                  'panic','TFT unavailable','watchdog','Returned from app','Name: EMUSD','rst:']):
                lines.append(line)
                print(line,flush=True)
            if 'TOUCH fail' in line or 'TFT unavailable' in line or 'assert failed' in line:
                proc.terminate()
                break
    log='\n'.join(lines)
    pos=0
    for event in events:
        pos=log.index(event,pos)+len(event)
    restored=flash.read_bytes()
    assert restored[slot:slot+len(new)]==new
    assert restored[0x12000:0x13000]==image[0x12000:0x13000]
    assert restored[0x9000:0xf000]==image[0x9000:0xf000] and restored[0xf20000:]==image[0xf20000:]
    assert call('mtype','-i',sd,dest+name)==old
    assert name+'.tmp' not in call('mdir','-i',sd,dest).decode()
    call('fsck.fat','-n',sd)
    print('PASS menu, identical backup, verified replacement, both NVS intact, FAT clean')
