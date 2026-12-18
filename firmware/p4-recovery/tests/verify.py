"""Offline checks for a complete ESP-IDF build. No device I/O."""
import hashlib
import pathlib
import re
project = pathlib.Path(__file__).resolve().parents[1]
version = re.search(r'set\(PROJECT_VER "([^"]+)"', (project/"CMakeLists.txt").read_text()).group(1).encode()
import struct
import sys

build = pathlib.Path(sys.argv[1])
expected = [
    ("nvs", 1, 2, 0x9000, 0x6000),
    ("otadata", 1, 0, 0xf000, 0x2000),
    ("phy_init", 1, 1, 0x11000, 0x1000),
    ("transaction", 1, 64, 0x12000, 0x1000),
    ("launch", 1, 65, 0x13000, 0x1000),
    ("nvs_backup", 1, 2, 0x14000, 0x6000),
    ("mig_log", 1, 66, 0x1a000, 0x1000),
    ("factory", 0, 0, 0x20000, 0x180000),
    ("active", 0, 16, 0x1a0000, 0xd80000),
    ("mesh_nvs", 1, 2, 0xf20000, 0x10000),
    ("mesh_fs", 1, 130, 0xf30000, 0xd0000),
]


def check(value, context):
    if not value:
        raise ValueError(context)


def table(blob):
    end = 0x9000
    for i, item in enumerate(expected):
        magic, kind, sub, start, size, label, flags = struct.unpack_from(
            "<HBBII16sI", blob, i * 32)
        name = label.rstrip(b"\0").decode()
        check(magic == 0x50aa and not flags, name)
        check((name, kind, sub, start, size) == item, item)
        check(start >= end and (kind or start % 65536 == 0), name)
        end = start + size
    check(end == 16 * 1024**2, end)
    pos = 32 * len(expected)
    check(blob[pos:pos+16] == b"\xeb\xeb" + b"\xff"*14, "unexpected partition")
    check(hashlib.md5(blob[:pos]).digest() == blob[pos+16:pos+32], "table MD5")
    check(all(v == 255 for v in blob[pos+32:]), "trailing table data")


def image(path, limit, project=None):
    data = (build / path).read_bytes()
    check(24 < len(data) <= limit and data[0] == 0xe9 and 0 < data[1] <= 16, path)
    check(int.from_bytes(data[12:14], "little") == 18, "expected ESP32-P4")
    check(data[23] == 1, "missing embedded SHA")
    if project:
        check(data[80:112].split(b"\0")[0] == project, "application identity")
        check(data[48:80].split(b"\0")[0] == version, "version")
    checksum, pos = 0xef, 24
    for _ in range(data[1]):
        length = struct.unpack_from("<I", data, pos + 4)[0]
        pos += 8
        check(pos + length <= len(data), "truncated segment")
        for value in data[pos:pos+length]:
            checksum ^= value
        pos += length
    pos = (pos // 16 + 1) * 16
    check(pos + 32 == len(data) and data[pos-1] == checksum, "XOR or length")
    check(hashlib.sha256(data[:pos]).digest() == data[pos:], "SHA256")
    print(path, len(data), hashlib.sha256(data).hexdigest())


partitions = (build / "partition_table/partition-table.bin").read_bytes()
table(partitions)
for index in (0, 32*6 + 8, 32*11 + 16):
    bad = bytearray(partitions)
    bad[index] ^= 1
    try:
        table(bad)
    except ValueError:
        continue
    raise ValueError("mutated table was accepted")
check((build / "ota_data_initial.bin").read_bytes() == b"\xff"*8192, "otadata")
image("bootloader/bootloader.bin", 0x8000 - 0x2000)
loader = (build / "bootloader/bootloader.bin").read_bytes()
print("Bootloader free bytes", 0x6000 - len(loader))
for marker in (b"R2: factory only", b"R2: ticket consumed, guest once"):
    check(marker in loader, "missing R2 selector")
image("p4-recovery.bin", 0x180000, b"p4-recovery")
print("PASS: P4 headers, segment XOR, SHA256, partition MD5, 16 MiB, factory + ota_0, blank otadata")
