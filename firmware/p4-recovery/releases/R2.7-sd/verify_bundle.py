#!/usr/bin/env python3
"""Check this SD bundle against the Recovery's embedded image catalog."""
from hashlib import sha256
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
RECOVERY = Path(__file__).resolve().parents[2]
CATALOG = (RECOVERY / "main" / "storage.hpp").read_text(encoding="utf-8")
import sys
if sys.argv[1:] not in ([], ["--live"]):
    raise SystemExit("usage: verify_bundle.py [--live]")
live = "--live" in sys.argv
print("R2.7 historical bundle, checking", "live" if live else "standard", "catalog")
catalog = CATALOG.split("catalog[] = {",1)[1].split("};",1)[0]
branches, shared = catalog.split("#endif",1)
standard_or_live = branches.split("#else")
if len(standard_or_live)!=2 or "defined(P4_LIVE_TABLE)" not in branches:
    raise SystemExit("Unexpected catalog structure")
CATALOG = standard_or_live[0 if live else 1] + shared.split("#ifdef P4_LIVE_TEST",1)[0]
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
    if key not in entries: raise SystemExit(f"{name}: rejected by selected catalog")
    print(f"PASS {name}: {len(image)} bytes, {sha256(image).hexdigest()}")
