"""P17. Run the unchanged R2 bootloader after seven software resets."""
import struct
import subprocess as sp
import sys
import tempfile
import zlib
from pathlib import Path

folder=Path(sys.argv[1])
base=(folder/'crash.virtual').read_bytes()
assert b'EMU ONLY ticket=' in base and len(base)==0x1000000
loader=(Path(__file__).resolve().parents[1]/'artifacts/R2/bootloader.bin').read_bytes()
assert base[0x2000:0x2000+len(loader)]==loader
size,digest=struct.unpack_from('<I32s',(folder/'cold.virtual').read_bytes(),0x13000)
assert digest==base[0x1a0000+size-32:0x1a0000+size]
with tempfile.TemporaryDirectory(dir=folder) as tmp:
    for case in range(1,8):
        ef=Path(tmp)/f'{case}.efuse'
        flash=Path(tmp)/'copy.virtual'
        flash.write_bytes(base)
        sp.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],
               stdout=sp.DEVNULL,check=True)
        stop='R2 TEST pending' if case==1 else 'EMU ONLY software reset returned'
        cmd=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
             '--psram-size','32M','--net','user','--firmware',flash,'--timeout','45s',
             '--save-state','--inject-on','Returned from app_main','--inject',f'ticket{case}\\n',
             '--exit-on',stop]
        raw=sp.check_output(cmd,stdin=sp.DEVNULL,stderr=sp.STDOUT).decode(errors='replace')
        (folder/f'ticket{case}.log').write_text(raw)
        log='\n'.join(l for l in raw.splitlines() if 'cli::' not in l)
        ticket=flash.read_bytes()[0x13000:0x13000+44]
        n,d,crc,marker=struct.unpack('<I32sII',ticket)
        assert n==size+(case==5) and d[1:]==digest[1:] and d[0]==digest[0]^(case==6)
        assert crc==zlib.crc32(ticket[:36])^(case==2)
        assert marker==(0xffff4231 if case==3 else 0)
        after=log.split(f'EMU ONLY ticket={case} ',1)[1]
        assert 'SW_CPU_RESET' in after and stop in after, after[-400:]
        assert ('ticket consumed, guest once' in after)==(case==1)
        assert ('R2: factory only' in after)==(case!=1)
        print(f'PASS T0{case}',after.splitlines()[0],stop,flush=True)
