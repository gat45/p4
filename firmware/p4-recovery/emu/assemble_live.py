"""Assemble a disposable 16 MiB image with the P4's existing table."""
from pathlib import Path
import hashlib
import subprocess
import sys

build=Path(sys.argv[1]).resolve(); out=Path(sys.argv[2])
if out.exists() or out.suffix!='.virtual': raise SystemExit('choose a new .virtual file')
subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'tests/verify_live.py'),str(build)],check=True)
image=bytearray(b'\xff'*0x1000000)
for start,stop,name in [(0x2000,0x8000,'bootloader/bootloader.bin'),
                         (0x8000,0x9000,'partition_table/partition-table.bin'),
                         (0xf000,0x11000,'ota_data_initial.bin'),
                         (0x20000,0x100000,'p4-recovery.bin')]:
 data=(build/name).read_bytes()
 if len(data)>stop-start: raise ValueError(f'{name} does not fit')
 image[start:start+len(data)]=data
out.write_bytes(image)
print('Live-table virtual SHA256',hashlib.sha256(image).hexdigest())
