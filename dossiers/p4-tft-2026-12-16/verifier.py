"""Read-only checks on the archived evidence. No hardware and no network."""
from pathlib import Path
import csv
import hashlib
import re
import struct

root = Path(__file__).resolve().parent

def require(test, name):
    if not test:
        raise SystemExit("FAIL " + name)

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def content(name):
    return (root/name).read_text(encoding="utf-8")

seen = set()
for line in content("SHA256SUMS").splitlines():
    expected, name = line.split("  ", 1)
    p = (root/name).resolve()
    require(root in p.parents and p.is_file() and name not in seen, name)
    require(digest(p) == expected, name)
    seen.add(name)
print("SHA256", len(seen), "OK")

fw = root/"firmwares"
data = (fw/"dual-tft.bin").read_bytes()
table = {}
for off in range(0, len(data), 32):
    record = data[off:off+32]
    if record[:2] == b"\xeb\xeb":
        require(hashlib.md5(data[:off], usedforsecurity=False).digest() == record[16:], "table MD5")
        break
    magic, typ, subtype, address, size, label, flags = struct.unpack("<HBBII16sI", record)
    require(magic == 0x50aa and address + size <= 16*1024*1024, "partition bounds")
    table[label.rstrip(b"\0").decode()] = (address, size)
else:
    raise SystemExit("missing partition checksum")
for row in csv.reader(content("firmwares/dual-tft.csv").splitlines(), skipinitialspace=True):
    if row and not row[0].startswith("#"):
        require(table[row[0]] == (int(row[3], 0), int(row[4], 0)), row[0])
slots = [table["slot0"], table["meshtastic"]]
require(slots == [(0x100000,0x680000),(0x780000,0x7e0000)], "slot layout")
parts = sorted(table.values())
require(all(a+s <= b for (a,s),(b,_) in zip(parts, parts[1:])), "overlap")
rows = list(csv.DictReader(content("preuves/tailles.tsv").splitlines(), delimiter="\t"))
for row in rows:
    file = fw/row["fichier"]
    size = file.stat().st_size
    require(size == int(row["octets"]) and file.read_bytes()[0] == 0xe9, file.name)
    for i, (_,capacity) in enumerate(slots):
        require(int(row[f"slot{i}_marge"]) == capacity-size, file.name)
print("DualMesh layout and", len(rows), "application sizes OK")
for name, expected in (("originalboot.log",6),("slot.log",1)):
    require(content("logs/"+name).count("HP_SYS_HP_WDT_RESET")==expected, name)
require(content("logs/muse2verify.log").count("verify OK (digest matched)")==3, "flash log")
require("WiFi companion OFF (pref)" in content("logs/official-status.txt"), "Wi-Fi status")
require("home screen loaded" in content("logs/bothboot.log"), "Meck home")
print("Logs OK, 7 watchdog resets, 3 flash checks, Wi-Fi off in reference run")
def config(name):
    return dict(re.findall(r"^\d+ CONFIG_(ESP_HOSTED_[A-Z0-9_]+)=(\S+)$",
                           content("preuves/"+name+".config.txt"), re.M))
left, right = config("Meck"), config("Muse")
require(len(left)>=10 and all(right.get(k)==v for k,v in left.items()), "selected Hosted settings")
print(len(left), "selected Hosted settings match. Runtime compatibility untested.")
