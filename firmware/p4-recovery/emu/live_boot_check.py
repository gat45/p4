"""Verify one Recovery-to-Meck handoff using the live partition layout."""
from pathlib import Path
import hashlib
import subprocess as sp
import sys
import tempfile

image_path, guest_path = map(Path,sys.argv[1:])
base=bytearray(image_path.read_bytes()); guest=guest_path.read_bytes()
assert len(base)==0x1000000 and len(guest)<=0x7e0000
assert hashlib.sha256(guest[:-32]).digest()==guest[-32:]
base[0x780000:0x780000+len(guest)]=guest
with tempfile.TemporaryDirectory(dir=image_path.parent) as tmp:
    root=Path(tmp); flash=root/'live-boot.virtual'; flash.write_bytes(base)
    ef=root/'p4.efuse'
    sp.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],check=True,stdout=sp.DEVNULL)
    args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
          '--psram-size','32M','--net','user','--firmware',flash,'--timeout','45s',
          '--save-state','--inject-on','Returned from app_main','--inject',r'boot\n',
          '--exit-on','R2: ticket consumed, guest once']
    raw=sp.check_output(args,stdin=sp.DEVNULL,stderr=sp.STDOUT).decode(errors='replace')
    (image_path.parent/'live_boot.log').write_text(raw)
    uart='\n'.join(x for x in raw.splitlines() if 'cli::' not in x)
    assert 'R2: recovery entered' in uart
    assert 'R2: ticket consumed, guest once' in uart
    result=flash.read_bytes()
    assert result[0x780000:0x780000+len(guest)]==guest
    # The selector consumes only the commit word at the end of the ticket.
    # The size and digest remain as forensic evidence until the next erase.
    assert result[0x13000+40:0x13000+44]==b'\0\0\0\0'
    print('PASS live table Recovery handoff to meshtastic/OTA_1 Meck slot')
