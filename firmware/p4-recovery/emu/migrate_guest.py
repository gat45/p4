"""Cold boot the actual R2.3 Meck TFT after import. Only synthetic NVS, no SD."""
from pathlib import Path
import tempfile
import subprocess as sp
import sys
import hashlib

factory, folder, app = map(Path, sys.argv[1:])
image = bytearray(factory.read_bytes())
guest = app.read_bytes()
assert factory.suffix == '.virtual' and len(image) == 0x1000000
assert guest[-32:] == hashlib.sha256(guest[:-32]).digest()
assert guest[-32:].hex().encode() in image[0x20000:0x1a0000]
assert b'Meck NVS mesh_nvs' in guest
old = (folder/'old.bin').read_bytes()
assert len(old) == 0x6000 and b'Synthetic62' in old and b'SynthP4' in old
image[0x9000:0xf000] = old
image[0x1a0000:0x1a0000+len(guest)] = guest
assert image[0xf20000:0xf30000] == b'\xff'*65536
with tempfile.TemporaryDirectory(dir=folder) as tmp:
    path = Path(tmp)/'guest.virtual'
    path.write_bytes(image)
    for cmd, stop in [('nvs-migrate','MIG result: Migration NVS verifiee'),
                      ('boot','MeckUI: home screen loaded')]:
        ef = Path(tmp)/(cmd+'.efuse')
        sp.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],
               stdout=sp.DEVNULL,check=True)
        args = ['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
                '--psram-size','32M','--net','user','--firmware',path,'--timeout','250s',
                '--save-state','--inject-on','Returned from app_main','--inject',cmd+r'\n',
                '--exit-on',stop]
        if cmd == 'boot':
            args += ['--i2c-dev','0:0x20,fill=0','--i2c-dev',
                     '0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20']
        with (folder/(cmd+'-guest.log')).open('wb') as log:
            sp.run(args,stdin=sp.DEVNULL,stdout=log,stderr=sp.STDOUT,check=True)
        uart = '\n'.join(l for l in (folder/(cmd+'-guest.log')).read_text(errors='replace').splitlines()
                         if 'cli::' not in l)
        assert stop in uart and uart.count('R2: recovery entered') == 1
        data = path.read_bytes()
        assert data[0x9000:0xf000] == data[0x14000:0x1a000] == old
        assert b'default-only' not in data[0xf20000:0xf30000]
        print('PASS',stop,'legacy and backup identical',flush=True)
    for marker in ('R2: ticket consumed', 'Meck WDT armed', 'Meck NVS mesh_nvs init=0',
                   'identity loaded from NVS', 'loadChannels: migrated 1 v1 channels',
                   'loadContacts: 63 contacts loaded from legacy NVS',
                   'loadPrefs: from NVS (name=SynthP4, freq=869.525, sf=9)'):
        assert marker in uart, marker
        print('PASS',marker)
