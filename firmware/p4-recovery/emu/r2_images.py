"""Generate ESP-EMU-only fixtures. Does not open any devices."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import zlib

here = Path(__file__).resolve().parent
mode, guest_path, output = sys.argv[1:4]
guest = Path(guest_path).read_bytes()
out = Path(output)
identity=guest[80:112].split(b'\0')[0]
freeze_meck=identity==b't-display-p4' and b'EMU ONLY LVGL frozen after four updates' in guest
if ((identity != b'confirm-crash' and not freeze_meck) or len(guest)>0xd80000
        or hashlib.sha256(guest[:-32]).digest()!=guest[-32:]):
    raise SystemExit('Expected test guest')
if mode == 'catalog':
    # Generate a separate storage header for a disposable copy of the entire project.
    if out.exists() or out.name!='storage.hpp':
        raise SystemExit('Choose a new storage.hpp outside the project')
    original = (here.parent/'main/storage.hpp').read_text(encoding='utf8')
    anchor = 'catalog[] = {'
    assert original.count(anchor)==1
    out.write_text(original.replace(anchor,anchor+'\n    {%d, "%s"}, // ESP-EMU ONLY' %
                                    (len(guest),guest[-32:].hex())),encoding='utf8')
    sys.exit(0)
if mode!='images':
    raise SystemExit('Use catalog or images')
out.mkdir(exist_ok=False)
build = Path(sys.argv[4])
base = out / 'empty.virtual'
subprocess.run([sys.executable,str(here/'assemble.py'),str(build),str(base)],check=True)
image=bytearray(base.read_bytes())
image[0x1a0000:0x1a0000+len(guest)]=guest
(out/'crash.virtual').write_bytes(image)
# IDF ota_seq=1, OTA_IMG_VALID with no grant. Standard bootloader must select ota_0.
seq=struct.pack('<I',1)
image[0xf000:0xf020]=seq+b'\xff'*20+struct.pack('<II',2,zlib.crc32(seq,0xffffffff))
(out/'valid.virtual').write_bytes(image)
broken=image.copy()
broken[0x20000]=0
(out/'damaged.virtual').write_bytes(broken)
body=struct.pack('<I',len(guest))+guest[-32:]
ticket=body+struct.pack('<II',zlib.crc32(body),0x52324231)
for name, record in [('torn',ticket[:42]+b'\xff\xff'),('spent',ticket[:40]+bytes(4)),
                     ('cold',ticket),('badcrc',bytes(4)+ticket[4:])]:
    image[0x13000:0x13000+44]=record
    (out/(name+'.virtual')).write_bytes(image)
