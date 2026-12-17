"""Read only the partition table from a local 16 MiB image or table file."""
import hashlib
from pathlib import Path
import struct
import sys

def read_table(path):
    if not path.is_file() or path.stat().st_size not in (3072,4096,0x1000000):
        raise ValueError('Expected a P4 partition table or a 16 MiB image')
    with path.open('rb') as src:
        if path.stat().st_size == 0x1000000:
            src.seek(0x8000)
        data = src.read(3072)
    if len(data)!=3072:
        raise ValueError('Short read')
    rows = {}
    for i in range(0,len(data),32):
        h = data[i:i+32]
        if h[:16] == b'\xeb\xeb'+b'\xff'*14:
            if not rows or hashlib.md5(data[:i]).digest()!=h[16:] or set(data[i+32:])-{255}:
                raise ValueError('Invalid MD5 or trailing bytes')
            return rows
        tag,kind,sub,addr,size,name,flags = struct.unpack('<HBBII16sI',h)
        label = name.split(b'\0')[0].decode('ascii')
        if (tag!=0x50aa or not label or label in rows or size==0 or addr<0x9000 or
            addr%4096 or (kind==0 and addr%65536) or addr+size>0x1000000 or
            any(a<addr+size and addr<a+n for a,n,*_ in rows.values())):
            raise ValueError(f'Invalid or overlapping entry at {i:#x}')
        rows[label] = (addr,size,kind,sub,flags)
    raise ValueError('Missing MD5')

if __name__ == '__main__':
    old, new = map(read_table,map(Path,sys.argv[1:]))
    print('MD5 verified for both tables. No data partitions read.')
    for label,(addr,size,kind,sub,flags) in old.items():
        overlaps = [k for k,(a,n,*_) in new.items() if addr<a+n and a<addr+size]
        print(label,hex(addr),hex(size),'unchanged' if old[label]==new.get(label)
              else 'overlaps '+', '.join(overlaps))
    print('Same layout' if list(old.items())==list(new.items()) else 'Different layouts')
