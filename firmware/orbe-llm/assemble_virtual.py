"""Assemble a 16 MiB virtual flash image for esp-emu from an IDF build.

Reads build/flash_args (offsets + files), writes a new .virtual file.
No serial port, no network, no device access.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

FLASH_BYTES = 0x1000000


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: assemble_virtual.py <build_dir> <out.virtual>")
    build = Path(sys.argv[1]).resolve()
    out = Path(sys.argv[2])
    if out.exists() or out.suffix != ".virtual":
        raise SystemExit("choose a new .virtual file")
    args = (build / "flash_args").read_text(encoding="utf-8").splitlines()
    image = bytearray(b"\xff" * FLASH_BYTES)
    placed = []
    for line in args[1:]:
        parts = line.split()
        if len(parts) != 2:
            raise ValueError(f"unexpected flash_args line: {line!r}")
        offset = int(parts[0], 16)
        data = (build / parts[1]).read_bytes()
        if offset < 0 or offset + len(data) > FLASH_BYTES:
            raise ValueError(f"{parts[1]} does not fit")
        image[offset:offset + len(data)] = data
        placed.append((hex(offset), parts[1], len(data)))
    out.write_bytes(image)
    print("placed", placed)
    print("Virtual flash SHA256", hashlib.sha256(image).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
