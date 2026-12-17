"""Produce non-bootable host fixtures and a test-only source copy in a new directory."""
import hashlib
from pathlib import Path
import re
import shutil
import struct
import sys

out = Path(sys.argv[1])
out.mkdir(exist_ok=False)
(out / "main").mkdir()
(out / "tests").mkdir()
tests = Path(__file__).resolve().parent
for name in ("host.cpp", "host.ps1", "flash_mock.hpp"):
    shutil.copyfile(tests / name, out / "tests" / name)
ticket = Path("bootloader_components/r2/ticket.h")
(out / ticket.parent).mkdir(parents=True)
shutil.copyfile(tests.parent / ticket, out / ticket)
source = (tests.parent / "main" / "storage.hpp").read_text(encoding="utf-8")
for filename, size in (("a.mock", 7965664), ("b.mock", 810992)):
    data = bytearray(size - 32)
    data[:2] = bytes([0xe9, 1])
    struct.pack_into("<H", data, 12, 18)
    data[23] = 1
    struct.pack_into("<II", data, 28, len(data) - 48, 0xabcd5432)
    digest = hashlib.sha256(data).digest()
    (out / filename).write_bytes(data + digest)
    source, n = re.subn(str(size) + ', "[0-9a-f]{64}"', f'{size}, "{digest.hex()}"', source)
    if n != 1:
        raise ValueError("unexpected allowlist")
(out / "main" / "storage.hpp").write_text(source, encoding="utf-8")
(out / "wrong.mock").write_bytes(b"not an ESP image")
