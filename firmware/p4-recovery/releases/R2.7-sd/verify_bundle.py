#!/usr/bin/env python3
"""Check this SD bundle against the Recovery's embedded image catalog."""
from hashlib import sha256
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
RECOVERY = Path(__file__).resolve().parents[2]
CATALOG = (RECOVERY / "main" / "storage.hpp").read_text(encoding="utf-8")
entries = {
    (int(size), digest.lower())
    for size, digest in re.findall(r'\{(\d+),\s*"([0-9a-f]{64})"\}', CATALOG)
}

for name in ("MECK092.bin", "JARVIX.bin"):
    image = (ROOT / "microSD" / "P4" / "firmware" / name).read_bytes()
    assert len(image) > 64 and image[0] == 0xE9, f"{name}: not an ESP app image"
    digest = sha256(image[:-32]).digest()
    assert image[-32:] == digest, f"{name}: appended ESP SHA-256 mismatch"
    key = (len(image), digest.hex())
    assert key in entries, f"{name}: digest is absent from Recovery catalog"
    print(f"PASS {name}: {len(image)} bytes, {sha256(image).hexdigest()}")
