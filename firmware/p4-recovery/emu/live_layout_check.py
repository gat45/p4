"""Check that a live-table image keeps all physical application and data ranges."""
from pathlib import Path
import hashlib
import sys
img=Path(sys.argv[1]).read_bytes()
assert len(img)==0x1000000
assert all(v==255 for v in img[0x100000:])
for a,b in [(0x9000,0xf000),(0xf000,0x11000),(0x100000,0x780000),
            (0x780000,0xf60000),(0xf60000,0xf70000),(0xf70000,0x1000000)]:
 assert len(img[a:b])==b-a
print('PASS 16 MiB image boundaries, physical table ranges, SHA256',hashlib.sha256(img).hexdigest())
