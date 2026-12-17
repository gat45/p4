"""Migrate synthetic Meck NVS on the real P4 partition layout in ESP-EMU."""
from pathlib import Path
import hashlib
import subprocess as sp
import sys
import tempfile

image_path, fixture_dir = map(Path,sys.argv[1:])
base=bytearray(image_path.read_bytes())
assert len(base)==0x1000000
old=(fixture_dir/'old.bin').read_bytes(); dest=(fixture_dir/'dest.bin').read_bytes()
assert len(old)==0x6000 and len(dest)==0x10000
for a,b in [(0x12000,0x20000),(0x14000,0x1a000),(0x1a000,0x20000)]:
    assert set(base[a:b])=={255}
base[0x9000:0xf000]=old
base[0xf60000:0xf70000]=dest
with tempfile.TemporaryDirectory(dir=image_path.parent) as tmp:
    root=Path(tmp); flash=root/'live.virtual'; flash.write_bytes(base)
    ef=root/'p4.efuse'
    sp.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],check=True,stdout=sp.DEVNULL)
    args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
          '--psram-size','32M','--net','user','--firmware',flash,'--timeout','30s',
          '--save-state','--inject-on','Returned from app_main','--inject',r'nvs-migrate\n',
          '--exit-on','MIG result:']
    raw=sp.check_output(args,stdin=sp.DEVNULL,stderr=sp.STDOUT).decode(errors='replace')
    (fixture_dir/'live_migration.log').write_text(raw)
    uart='\n'.join(x for x in raw.splitlines() if 'cli::' not in x)
    assert 'R2: recovery entered' in uart and 'MIG result: Migration NVS verifiee' in uart
    result=flash.read_bytes()
    assert result[0x9000:0xf000]==old
    assert result[0x14000:0x1a000]==old
    assert result[0xf60000:0xf70000]!=dest
    assert result[0x12000:0x12000+0x1000] == base[0x12000:0x12000+0x1000]
    assert result[0x1a000:0x1b000] != base[0x1a000:0x1b000]
    print('PASS live table migration, source preserved, raw backup verified, mesh_nvs destination written')
