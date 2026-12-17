"""Assemble a new 16 MiB FILE for esp-emu. No serial, network or device APIs."""
import hashlib
from pathlib import Path
import subprocess
import sys
build = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2])
if out.suffix != '.virtual' or not out.parent.is_dir():
    raise SystemExit('Pass a new .virtual file')
subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'tests/verify.py'),
                str(build)], check=True)
image = bytearray(b'\xff' * 0x1000000)
for start, stop, name in [(0x2000,0x8000,'bootloader/bootloader.bin'),
                          (0x8000,0x9000,'partition_table/partition-table.bin'),
                          (0xf000,0x11000,'ota_data_initial.bin'),
                          (0x20000,0x1a0000,'p4-recovery.bin')]:
    b = (build / name).read_bytes()
    if not b or len(b) > stop-start:
        raise ValueError(name)
    image[start:start+len(b)] = b
with out.open('xb') as f:
    f.write(image)
print('Virtual flash SHA256',hashlib.sha256(image).hexdigest())
