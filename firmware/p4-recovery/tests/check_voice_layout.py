"""Read-only check of the standalone ORBE Voice package vs R2.9. No serial I/O."""
from pathlib import Path
import hashlib
import sys
import struct

bundle = Path(sys.argv[1])
recovery = Path(__file__).resolve().parents[1] / 'artifacts'
def require(ok, message):
    if not ok:
        raise ValueError(message)

for line in (bundle/'SHA256SUMS').read_text(encoding='utf-8-sig').splitlines():
    digest, name = line.split()
    require(Path(name).name == name and '\\' not in name, "unsafe name")
    actual = hashlib.sha256((bundle/name).read_bytes()).hexdigest()
    print(name, 'OK' if actual == digest else 'MISMATCH', actual)

merged = (bundle/'orbe_voice_merged.bin').read_bytes()
for o, name in [(0x2000, 'bootloader.bin'), (0x8000, 'partition-table.bin'), (0x10000, 'lang_p4.bin')]:
    image = (bundle/name).read_bytes()
    print(f'{name} at {o:#x} matches merged:', merged[o:o+len(image)] == image)

app = (bundle/'lang_p4.bin').read_bytes()
require(app[0]==233 and app[23]==1 and int.from_bytes(app[12:14], 'little')==18, "expected hashed P4 app")
require(hashlib.sha256(app[:-32]).digest()==app[-32:], "invalid appended hash")
print('App length',len(app),'embedded digest',app[-32:].hex())
table = (recovery/'R2.8-live/partition_table/partition-table.bin').read_bytes()
print('Standalone layout matches live:', table == (bundle/'partition-table.bin').read_bytes())
for off in range(0,len(table),32):
    magic,typ,sub,start,size,label,flags=struct.unpack_from('<HBBII16sI',table,off)
    if magic!=0x50aa:
        break
    label=label.split(b'\0')[0].decode('ascii')
    n=min(start+size,0x10000+len(app))-max(start,0x10000)
    if n>0:
        print(f'Standalone app overlaps {label} by {n} bytes')
    if typ==0 and sub in (16,17):
        print(f'{label} size margin if used alone: {size-len(app)} bytes')
factory = (recovery/'R2.9-live/p4-recovery.bin').read_bytes()
print('App digest text present in R2.9 catalog:',app[-32:].hex().encode() in factory)
print('Size alone does not establish bootability. No image was installed.')
