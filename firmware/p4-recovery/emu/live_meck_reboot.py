"""Run from the ESP-EMU directory. Only disposable flash and eFuses."""
from pathlib import Path
import subprocess as sp
import tempfile
import hashlib
import sys

build = Path(sys.argv[1]).resolve()
guest = (build/'MECK092.bin').read_bytes()
assert len(guest) <= 0x7e0000 and hashlib.sha256(guest[:-32]).digest() == guest[-32:]
with tempfile.TemporaryDirectory(dir='.') as tmp:
    flash = Path(tmp)/'test.virtual'
    efuse = Path(tmp)/'test.efuse'
    sp.run([sys.executable, Path(__file__).with_name('assemble_live.py'), build, flash],check=True)
    sp.run([sys.executable,'make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',efuse],check=True)
    with flash.open('r+b') as f:
        f.seek(0x780000)
        f.write(guest)
    args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',efuse,
          '--psram-size','32M','--net','user','--firmware',flash,'--timeout','150s','--save-state',
          '--i2c-dev','0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20',
          '--i2c-dev','0:0x20,fill=0']
    def run(extra,markers):
        raw=sp.run(args+extra,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=200)
        log='\n'.join(x for x in raw.stdout.decode(errors='replace').splitlines() if 'cli::' not in x)
        pos=0
        for marker in markers:
            if marker not in log[pos:]:
                print(log[-2200:])
                raise RuntimeError(marker)
            pos=log.index(marker,pos)+len(marker)
            print(marker,flush=True)
        assert not raw.returncode and 'panic' not in log and 'assert failed' not in log
        return log
    once='R2: ticket consumed, guest once'
    home='MeckUI: home screen loaded'
    run(['--inject-on','Returned from app_main','--inject',r'boot\n','--exit-on',home],
        ['R2: recovery entered',once,'0.9.2-tft-at','Meck NVS mesh_nvs init=0',home])
    assert flash.read_bytes()[0x13028:0x1302c]==bytes(4)
    restarted=run(['--exit-on','Returned from app_main'],['R2: factory only','R2: recovery entered','Returned from app_main'])
    assert once not in restarted
    print('PASS simulated cold restart to Recovery, no physical TFT check')
