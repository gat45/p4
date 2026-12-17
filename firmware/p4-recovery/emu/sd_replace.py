"""Run in the WSL2 ESP-EMU directory. Synthetic SD/flash files only."""
from pathlib import Path
import tempfile
import subprocess as sp
import sys
import hashlib
import shutil

folder,old_path,new_path=map(Path,sys.argv[1:4])
points=list(map(int,sys.argv[4:])) or [6,7,8,1,2,3,4,5]
base=(folder/'empty.virtual').read_bytes()
old,new=old_path.read_bytes(),new_path.read_bytes()
slot=0x1a0000
end=0xf20000
assert len(base)==0x1000000 and old!=new
for blob in (old,new):
    assert 65536<len(blob)<=end-slot
    assert hashlib.sha256(blob[:-32]).digest()==blob[-32:]
    assert blob[-32:].hex().encode() in base[0x20000:slot]
name='save-'+old[-32:].hex()+'.bin'
dest='::/P4/firmware/'
def call(*args,**kw):
    return sp.check_output(args,stderr=sp.STDOUT,**kw)
def digest(b):
    return hashlib.sha256(b).hexdigest()

def run(root,point):
    flash=root/'flash.virtual'
    card=root/'card.img'
    image=bytearray(base)
    image[slot:slot+len(old)]=old
    flash.write_bytes(image)
    call('mkfs.fat','-C','-F','32',card,'65536')
    call('mmd','-i',card,'::/P4',dest.rstrip('/'))
    call('mcopy','-i',card,new_path,dest+'new.bin')
    def boot(i,marker):
        ef=root/f'{i}.efuse'
        call('python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef)
        args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
              '--psram-size','32M','--net','user','--firmware',flash,'--sd',str(card)+',slot=0',
              '--timeout','240s','--save-state','--inject-on','Returned from app_main',
              '--inject',f'cut{i}\\n','--exit-on',marker]
        log=call(*args,stdin=sp.DEVNULL).decode(errors='replace')
        (folder/f'sd-{point}-{i}.log').write_text(log)
        uart='\n'.join(l for l in log.splitlines() if 'cli::' not in l)
        assert 'R2: recovery entered' in uart and 'SD mounted' in uart and marker in uart
        assert 'guest once' not in uart and ('TEST install failed' in uart)==(marker=='TEST install failed')
        b=flash.read_bytes()
        assert len(b)==len(base) and b[:0x12000]==base[:0x12000]
        assert b[0x13000:slot]==base[0x13000:slot] and b[end:]==base[end:]
        return b
    cut=boot(point,f'CUT READY {point}')
    listing=call('mdir','-i',card,dest).decode()
    if point in [6,7,8,1]:
        assert cut[slot:end]==image[slot:end]
    if point in [6,7,8]:
        assert cut[0x12000:0x13000]==base[0x12000:0x13000]
    else:
        rec=cut[0x12000:0x12044]
        assert rec[4:36]==old[-32:] and hashlib.sha256(rec[:36]).digest()==rec[36:]
    if point in [6,7]:
        assert name+'.tmp' in listing
        tmp=call('mtype','-i',card,dest+name+'.tmp')
        if point==7:
            assert tmp==old
        check=sp.run(['fsck.fat','-n',card],stdout=sp.PIPE,stderr=sp.STDOUT)
        if point==6:
            assert tmp!=old
            retry=boot(0,'TEST install failed')
            assert retry==cut
            print('BLOCKED cut 6: incomplete backup retained, no flash change, temporary bytes',
                  len(tmp),'fsck',check.returncode,flush=True)
            print(check.stdout.decode(errors='replace').replace(str(card),'card.img'),flush=True)
            return
        assert check.returncode==0
    else:
        assert call('mtype','-i',card,dest+name)==old
    n={2:0,3:65536,4:len(new),5:len(new)}.get(point)
    if n is not None:
        assert cut[slot:slot+n]==new[:n]
        assert cut[slot+n:slot+len(new)]==b'\xff'*(len(new)-n)
    if point in [2,3]:
        result=boot(9,'TEST verified')
        assert result[slot:slot+len(old)]==old
        outcome='restored previous image'
    else:
        result=boot(0,'TEST verified')
        assert result[slot:slot+len(new)]==new
        outcome='verified replacement'
    assert result[0x12000:0x13000]==base[0x12000:0x13000]
    assert call('mtype','-i',card,dest+name)==old
    call('fsck.fat','-n',card)
    print('PASS cut',point,'backup identical,',outcome,'journal empty, FAT clean',flush=True)

print('old',len(old),digest(old),'new',len(new),digest(new),flush=True)
for point in points:
    assert point in range(1,9)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        run(Path(temp),point)
