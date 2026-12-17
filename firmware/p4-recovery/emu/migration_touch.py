"""Verify the TFT migration button without sending UART commands. ESP-EMU only."""
from pathlib import Path
import tempfile
import hashlib
import subprocess as sp
import sys
from nvs_fixture import decode

panel, folder = map(Path, sys.argv[1:])
assert panel.suffix == '.virtual'
base = bytearray(panel.read_bytes())
assert len(base)==0x1000000 and b'TOUCH migration stage=' in base
legacy, backup = slice(0x9000,0xf000), slice(0x14000,0x1a000)
journal, mesh = slice(0x1a000,0x1b000), slice(0xf20000,0xf30000)
for region in (legacy, backup, journal, mesh):
    assert set(base[region]) == {255}
base[legacy] = (folder/'old.bin').read_bytes()
base[mesh] = (folder/'dest.bin').read_bytes()
assert b'Synthetic62' in base[legacy] and b'dest-only' in base[mesh]
expected = decode(base[legacy])
del expected['foreign','other']
assert len(expected)==9
expected.update(decode(base[mesh]))

with tempfile.TemporaryDirectory(dir=folder) as tmp:
    root = Path(tmp)
    flash = root/'screen.virtual'
    def run(image, name, stop):
        print(name,flush=True)
        flash.write_bytes(image)
        ef = root/(name+'.efuse')
        sp.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],
               stdout=sp.DEVNULL,check=True)
        args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
              '--psram-size','32M','--net','user','--firmware',flash,'--timeout','200s',
              '--save-state','--i2c-dev','0:0x20,fill=0','--i2c-dev','1:0x28,fill=0,reg=0x00=0x80',
              '--i2c-dev','0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20',
              '--exit-on',stop]
        lines=[]
        with sp.Popen(args,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT) as proc:
            for raw in proc.stdout:
                line=raw.decode(errors='replace').strip()
                if 'cli::' in line:
                    continue
                lines.append(line)
                if any(k in line for k in ('TOUCH','R2:', 'MIG ','assert failed','panic','TFT unavailable')):
                    print(line,flush=True)
                if 'TOUCH fail' in line or 'TFT unavailable' in line or 'assert failed' in line:
                    proc.terminate()
                    break
        log='\n'.join(lines)
        assert proc.returncode==0 and log.count('R2: recovery entered')==1 and 'guest once' not in log
        events=['TOUCH migration stage=0','TOUCH release stage=0','TOUCH migration short ignored']
        if stop!=events[-1]:
            events+=['TOUCH migration stage=1',stop]
        pos=0
        for event in events:
            pos=log.index(event,pos)+len(event)
        assert 'MIG ' not in log[:log.index('TOUCH migration short ignored')]
        data=flash.read_bytes()
        for region in [slice(0,backup.start),slice(journal.stop,mesh.start),slice(mesh.stop,None)]:
            assert data[region]==image[region]
        return data

    assert run(base,'tap','TOUCH migration short ignored')==base
    partial=run(base,'cut','MIG first key verified')
    assert partial[backup]==base[legacy] and 2<len(decode(partial[mesh]))<len(expected)
    final=run(partial,'resume','TOUCH final Migration NVS verifiee')
    assert decode(final[mesh])==expected and final[backup]==base[legacy]
    assert final[journal][4:36]==hashlib.sha256(base[legacy]).digest()
    assert run(final,'repeat','TOUCH final Migration deja terminee')==final
    other=base.copy()
    other[mesh]=(folder/'conflict.bin').read_bytes()
    refused=run(other,'conflict','TOUCH final Conflit NVS - import refuse')
    assert refused[mesh]==other[mesh] and refused[backup]==base[legacy]
    print('PASS TFT migration: short, hold, interruption, resume, repeat, conflict')
