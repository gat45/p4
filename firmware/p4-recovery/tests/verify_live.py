"""Validate the P4's existing partition table and compact Recovery image."""
from pathlib import Path
import hashlib
import struct
import sys

build=Path(sys.argv[1])
expected=[
 ('nvs',1,2,0x9000,0x6000),('otadata',1,0,0xf000,0x2000),
 ('phy_init',1,1,0x11000,0x1000),('factory',0,0,0x20000,0xe0000),
 ('slot0',0,16,0x100000,0x680000),('meshtastic',0,17,0x780000,0x7e0000),
 ('mesh_nvs',1,2,0xf60000,0x10000),('mesh_fs',1,130,0xf70000,0x90000)]
table=(build/'partition_table/partition-table.bin').read_bytes()
rows=[]
for i in range(0,3072,32):
 h=table[i:i+32]
 if h[:16]==b'\xeb\xeb'+b'\xff'*14:
  assert hashlib.md5(table[:i]).digest()==h[16:32]
  assert set(table[i+32:]) <= {255}
  break
 magic,kind,sub,addr,size,label,flags=struct.unpack('<HBBII16sI',h)
 rows.append((label.rstrip(b'\0').decode(),kind,sub,addr,size))
assert rows==expected, rows
app=(build/'p4-recovery.bin').read_bytes()
assert 24<len(app)<=0xe0000 and app[0]==0xe9
assert hashlib.sha256(app[:-32]).digest()==app[-32:]
loader=(build/'bootloader/bootloader.bin').read_bytes()
assert len(loader)<=0x6000
print('PASS live table, factory limit, app SHA256, bootloader budget')
