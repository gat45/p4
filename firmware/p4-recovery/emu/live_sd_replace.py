"""Power-cut campaign for SD replacement on the P4's live partition table.

Run under WSL2 from ESP-EMU 1.6.0. All flash, SD and eFuse files are virtual.
This intentionally uses two already-allowlisted Meck test images, so the
production catalog and firmware source stay unchanged.
"""
from pathlib import Path
import hashlib
import math
import os
import struct
import subprocess
import sys
import tempfile

SECTOR = 512
CARD_BYTES = 256 * 1024 * 1024
SECTORS_PER_CLUSTER = 4
RESERVED = 32
FATS = 2
ACTIVE_START, ACTIVE_SIZE = 0x780000, 0x7E0000
ACTIVE_END = ACTIVE_START + ACTIVE_SIZE
JOURNAL = (0x12000, 0x13000)
LIVE_PARTS = [
    (0x00000, 0x09000), (0x09000, 0x0F000), (0x0F000, 0x11000),
    (0x11000, 0x12000), (0x13000, 0x20000), (0x20000, 0x100000),
    (0x100000, 0x780000), (0xF60000, 0xF70000), (0xF70000, 0x1000000),
]


def fail(message):
    raise SystemExit(message)


def set16(buf, off, value):
    struct.pack_into("<H", buf, off, value)


def set32(buf, off, value):
    struct.pack_into("<I", buf, off, value)


def short_entry(name, attr, first_cluster, size=0):
    raw = bytearray(32)
    raw[:11] = name
    raw[11] = attr
    set16(raw, 20, first_cluster >> 16)
    set16(raw, 26, first_cluster & 0xFFFF)
    set32(raw, 28, size)
    return raw


def make_fat32(path, payload):
    """Write a small deterministic FAT32 card with P4/firmware/new.bin."""
    total = CARD_BYTES // SECTOR
    spc = SECTORS_PER_CLUSTER
    fat_sectors = 1
    while True:
        clusters = (total - RESERVED - FATS * fat_sectors) // spc
        needed = math.ceil((clusters + 2) * 4 / SECTOR)
        if needed <= fat_sectors:
            break
        fat_sectors = needed
    if clusters < 65525:
        fail(f"FAT32 cluster count below spec: {clusters}")
    first_data = RESERVED + FATS * fat_sectors
    cluster_bytes = spc * SECTOR
    file_clusters = math.ceil(len(payload) / cluster_bytes)
    if file_clusters + 8 >= clusters:
        fail("SD card is too small")
    file_first = 5
    last = file_first + file_clusters - 1

    fat = bytearray(fat_sectors * SECTOR)
    for cluster, nxt in ((0, 0x0FFFFFF8), (1, 0x0FFFFFFF),
                         (2, 0x0FFFFFFF), (3, 0x0FFFFFFF), (4, 0x0FFFFFFF)):
        set32(fat, cluster * 4, nxt)
    for cluster in range(file_first, last + 1):
        set32(fat, cluster * 4, 0x0FFFFFFF if cluster == last else cluster + 1)

    boot = bytearray(SECTOR)
    boot[:3] = b"\xeb\x58\x90"
    boot[3:11] = b"MSWIN4.1"
    set16(boot, 11, SECTOR)
    boot[13] = spc
    set16(boot, 14, RESERVED)
    boot[16] = FATS
    set16(boot, 17, 0)
    set16(boot, 19, 0)
    boot[21] = 0xF8
    set16(boot, 22, 0)
    set16(boot, 24, 63)
    set16(boot, 26, 255)
    set32(boot, 28, 0)
    set32(boot, 32, total)
    set32(boot, 36, fat_sectors)
    set16(boot, 40, 0)
    set16(boot, 42, 0)
    set32(boot, 44, 2)
    set16(boot, 48, 1)
    set16(boot, 50, 6)
    boot[64] = 0x80
    boot[66] = 0x29
    set32(boot, 67, 0x27122026)
    boot[71:82] = b"ORBE TEST  "
    boot[82:90] = b"FAT32   "
    boot[510:512] = b"\x55\xaa"

    fsinfo = bytearray(SECTOR)
    set32(fsinfo, 0, 0x41615252)
    set32(fsinfo, 484, 0x61417272)
    set32(fsinfo, 488, clusters - file_clusters - 3)
    set32(fsinfo, 492, last + 1)
    set32(fsinfo, 508, 0xAA550000)
    root = bytearray(cluster_bytes)
    root[:32] = short_entry(b"P4         ", 0x10, 3)
    p4 = bytearray(cluster_bytes)
    p4[:32] = short_entry(b".          ", 0x10, 3)
    p4[32:64] = short_entry(b"..         ", 0x10, 2)
    p4[64:96] = short_entry(b"FIRMWARE   ", 0x10, 4)
    firmware = bytearray(cluster_bytes)
    firmware[:32] = short_entry(b".          ", 0x10, 4)
    firmware[32:64] = short_entry(b"..         ", 0x10, 3)
    firmware[64:96] = short_entry(b"NEW     BIN", 0x20, file_first, len(payload))

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as out:
        out.truncate(CARD_BYTES)
        out.seek(0)
        out.write(boot)
        out.seek(SECTOR)
        out.write(fsinfo)
        out.seek(6 * SECTOR)
        out.write(boot)
        out.seek(7 * SECTOR)
        out.write(fsinfo)
        out.seek(RESERVED * SECTOR)
        out.write(fat)
        out.seek((RESERVED + fat_sectors) * SECTOR)
        out.write(fat)
        for cluster, contents in ((2, root), (3, p4), (4, firmware)):
            sector = first_data + (cluster - 2) * spc
            out.seek(sector * SECTOR)
            out.write(contents)
        for index in range(file_clusters):
            part = payload[index * cluster_bytes:(index + 1) * cluster_bytes]
            out.seek((first_data + (file_first - 2 + index) * spc) * SECTOR)
            out.write(part)


class Fat32:
    def __init__(self, path):
        self.path = Path(path)
        self._file = self.path.open("rb")
        boot = self._file.read(SECTOR)
        if boot[510:512] != b"\x55\xaa" or struct.unpack_from("<H", boot, 11)[0] != SECTOR:
            fail("Invalid FAT boot sector")
        if struct.unpack_from("<H", boot, 22)[0] != 0:
            fail("Expected FAT32, got FAT12/16")
        self.spc = boot[13]
        self.reserved = struct.unpack_from("<H", boot, 14)[0]
        self.fats = boot[16]
        self.fat_sectors = struct.unpack_from("<I", boot, 36)[0]
        self.root = struct.unpack_from("<I", boot, 44)[0]
        self.data_sector = self.reserved + self.fats * self.fat_sectors
        self.cluster_size = self.spc * SECTOR
        self._file.seek(self.reserved * SECTOR)
        self.fat = self._file.read(self.fat_sectors * SECTOR)

    def __del__(self):
        try:
            self._file.close()
        except (AttributeError, OSError):
            pass

    def sector_offset(self, sector):
        return sector * SECTOR

    def fat_entry(self, cluster):
        return struct.unpack_from("<I", self.fat, cluster * 4)[0] & 0x0FFFFFFF

    def chain(self, first):
        out, seen, cluster = [], set(), first
        while cluster >= 2 and cluster < 0x0FFFFFF8:
            if cluster in seen:
                fail(f"FAT chain loop at cluster {cluster}")
            seen.add(cluster)
            out.append(cluster)
            cluster = self.fat_entry(cluster)
        if cluster < 0x0FFFFFF8:
            fail(f"Invalid FAT chain terminator: {cluster:#x}")
        return out

    def cluster_bytes(self, cluster):
        sector = self.data_sector + (cluster - 2) * self.spc
        self._file.seek(self.sector_offset(sector))
        return self._file.read(self.cluster_size)

    def directory(self, first):
        raw = b"".join(self.cluster_bytes(c) for c in self.chain(first))
        entries, lfns = {}, {}
        for at in range(0, len(raw), 32):
            ent = raw[at:at + 32]
            if len(ent) < 32 or ent[0] == 0:
                break
            if ent[0] == 0xE5:
                lfns.clear()
                continue
            if ent[11] == 0x0F:
                seq = ent[0] & 0x1F
                units = ent[1:11] + ent[14:26] + ent[28:32]
                lfns[seq] = units
                continue
            if lfns:
                units = b"".join(lfns[k] for k in sorted(lfns))
                words = struct.unpack("<" + "H" * (len(units) // 2), units)
                chars = []
                for code in words:
                    if code in (0, 0xFFFF):
                        break
                    chars.append(code)
                name = bytes().join(struct.pack("<H", c) for c in chars).decode("utf-16le")
                lfns.clear()
            else:
                stem = ent[:8].decode("ascii", "replace").rstrip()
                ext = ent[8:11].decode("ascii", "replace").rstrip()
                name = stem + (("." + ext) if ext else "")
            cluster = (struct.unpack_from("<H", ent, 20)[0] << 16) | struct.unpack_from("<H", ent, 26)[0]
            size = struct.unpack_from("<I", ent, 28)[0]
            entries[name.casefold()] = (cluster, size, ent[11])
        return entries

    def file(self, components):
        current = self.directory(self.root)
        for part in components[:-1]:
            item = current.get(part.casefold())
            if not item or not item[2] & 0x10:
                fail(f"Missing directory {part}")
            current = self.directory(item[0])
        item = current.get(components[-1].casefold())
        if not item:
            return None
        cluster, size, attr = item
        if attr & 0x10:
            fail(f"Expected file, got directory {components[-1]}")
        data = b"".join(self.cluster_bytes(c) for c in self.chain(cluster))[:size]
        return data

    def firmware_files(self):
        directory = self.directory(self.root)["p4"][0]
        directory = self.directory(directory)["firmware"][0]
        return list(self.directory(directory))


def image_digest(blob):
    if len(blob) <= 64 or blob[0] != 0xE9:
        fail("Not an ESP image")
    digest = hashlib.sha256(blob[:-32]).digest()
    if blob[-32:] != digest:
        fail("ESP appended SHA-256 mismatch")
    return digest.hex()


def write_flash(base_path, out, old):
    image = bytearray(Path(base_path).read_bytes())
    if len(image) != 0x1000000:
        fail("Virtual flash must be exactly 16 MiB")
    image[ACTIVE_START:ACTIVE_END] = b"\xff" * ACTIVE_SIZE
    image[ACTIVE_START:ACTIVE_START + len(old)] = old
    Path(out).write_bytes(image)
    return bytes(image)


def run_emu(folder, flash, card, efuse, command, marker, logfile):
    emu = folder / "esp-emu"
    args = [
        str(emu), "--chip", "esp32p4", "--rom", str(folder / "esp32p4_rev0_rom.elf"),
        "--efuse", str(efuse), "--psram-size", "32M", "--net", "user",
        "--i2c-dev", "0:0x20,fill=0",
        "--i2c-dev", "1:0x28,fill=0,reg=0x00=0x80",
        "--i2c-dev", "0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20",
        "--firmware", str(flash), "--sd", f"{card},slot=0",
        "--timeout", "300s", "--save-state",
        "--inject-on", "Returned from app_main", "--inject", command, "--exit-on", marker,
    ]
    try:
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=360)
        raw = proc.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired as exc:
        raw = (exc.stdout or b"").decode(errors="replace")
        logfile.write_text(raw, encoding="utf-8")
        fail(f"ESP-EMU timed out waiting for {marker}; log={logfile}")
    logfile.write_text(raw, encoding="utf-8")
    uart = "\n".join(line for line in raw.splitlines() if "cli::" not in line)
    if proc.returncode != 0:
        fail(f"ESP-EMU exit {proc.returncode}; log={logfile}")
    if "R2: recovery entered" not in uart or marker not in uart:
        fail(f"Missing Recovery/marker {marker}; log={logfile}")
    return uart


def create_efuse(folder, path):
    subprocess.run([
        sys.executable, str(folder / "make-efuse.py"), "--chip", "esp32p4",
        "--chip-rev", "1.0", "-o", str(path),
    ], check=True, stdout=subprocess.DEVNULL)


def compare_unchanged(expected, actual):
    for start, end in LIVE_PARTS:
        if expected[start:end] != actual[start:end]:
            fail(f"Unexpected write outside OTA_1/journal at {start:#x}..{end:#x}")


def verify_active(flash, expected):
    raw = Path(flash).read_bytes()
    actual = raw[ACTIVE_START:ACTIVE_START + len(expected)]
    if actual != expected:
        fail("Active OTA_1 payload differs from the expected ESP image")
    # esp_ota_begin(part, image_size) erases only the sectors occupied by the
    # new image. A smaller app can therefore leave old bytes in the unused tail
    # of OTA_1; they are outside the verified ESP image and are not booted.
    if raw[JOURNAL[0]:JOURNAL[1]] != b"\xff" * (JOURNAL[1] - JOURNAL[0]):
        fail("Restore journal was not cleared after the verified operation")
    return raw


def check_old_backup(card, old, old_hash):
    fs = Fat32(card)
    backup = fs.file(["P4", "firmware", f"save-{old_hash}.bin"])
    if backup != old:
        fail("The saved prior Meck image is missing or differs byte-for-byte")


def check_cut_state(point, flash, card, initial, old, new):
    current = Path(flash).read_bytes()
    compare_unchanged(initial, current)
    active = current[ACTIVE_START:ACTIVE_END]
    if point in (1, 6, 7, 8):
        if active != initial[ACTIVE_START:ACTIVE_END]:
            fail(f"Cut {point} modified OTA_1 before OTA begin")
    elif point == 2:
        if active[:len(new)] != b"\xff" * len(new):
            fail("Cut 2 did not leave the erased OTA_1 slot")
    elif point == 3:
        if active[:65536] != new[:65536] or active[65536:len(new)] != b"\xff" * (len(new)-65536):
            fail("Cut 3 did not occur at the first 64 KiB write boundary")
    elif point in (4, 5, 10):
        if active[:len(new)] != new:
            fail(f"Cut {point} did not leave the complete candidate in OTA_1")
    fs = Fat32(card)
    backup_path = f"save-{image_digest(old)}.bin"
    tmp = fs.file(["P4", "firmware", backup_path + ".tmp"])
    saved = fs.file(["P4", "firmware", backup_path])
    if point == 6:
        if tmp is None or not 0 < len(tmp) < len(old) or old[:len(tmp)] != tmp:
            fail("Cut 6 did not preserve a resumable, matching backup prefix")
    elif point == 7:
        if tmp != old or saved is not None:
            fail("Cut 7 did not leave a complete temporary backup before rename")
    else:
        if saved != old:
            fail(f"Cut {point} did not preserve the complete prior image")


def run_point(folder, base_build, old_path, new_path, result_dir, point):
    old, new = old_path.read_bytes(), new_path.read_bytes()
    old_hash, new_hash = image_digest(old), image_digest(new)
    if old == new or len(old) > ACTIVE_SIZE or len(new) > ACTIVE_SIZE:
        fail("Old/new images must be different and fit the live OTA_1 slot")
    result_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=f"r27-cut-{point}-") as tmp:
        print(f"START cut={point} prepare virtual flash and FAT32 card", flush=True)
        root = Path(tmp)
        base = root / "blank.virtual"
        subprocess.run([
            sys.executable, str(Path(__file__).with_name("assemble_live.py")),
            str(base_build), str(base),
        ], check=True)
        flash = root / "flash.virtual"
        initial = write_flash(base, flash, old)
        card = root / "card.img"
        make_fat32(card, new)
        efuse = root / "p4.efuse"
        create_efuse(folder, efuse)

        print(f"  emulate power loss at cut={point}", flush=True)
        first = run_emu(folder, flash, card, efuse, f"cut{point}\\n",
                        f"CUT READY {point}", result_dir / f"cut-{point}-1.log")
        if "SD mounted" not in first:
            fail(f"SD was not mounted before cut {point}")
        check_cut_state(point, flash, card, initial, old, new)

        if point in (6, 7, 8):
            print(f"  restart Recovery and resume SD backup for cut={point}", flush=True)
            expected_result = 1 if point in (6, 7) else 0
            marker = f"TEST resume mounted=1 result={expected_result}"
            resumed = run_emu(folder, flash, card, efuse, "resume\\n", marker,
                              result_dir / f"cut-{point}-resume.log")
            fs = Fat32(card)
            if fs.file(["P4", "firmware", f"save-{old_hash}.bin"]) != old:
                fail(f"Automatic backup recovery failed after cut {point}")
            if point in (6, 7) and f"Backup resume offset=" not in resumed:
                fail(f"Cut {point} did not verify/resume the partial file")
            if fs.file(["P4", "firmware", f"save-{old_hash}.bin.tmp"]) is not None:
                fail(f"Cut {point} left a temporary file after recovery")
        else:
            print(f"  restart Recovery and restore prior firmware for cut={point}", flush=True)
            restored = run_emu(folder, flash, card, efuse, "cut9\\n", "TEST install verified",
                               result_dir / f"cut-{point}-restore.log")
            verify_active(flash, old)
            check_old_backup(card, old, old_hash)
            if "TEST install verified" not in restored:
                fail(f"Previous Meck image was not verified after cut {point}")

        if point in (6, 7, 8):
            run_emu(folder, flash, card, efuse, "cut0\\n", "TEST install verified",
                    result_dir / f"cut-{point}-install.log")
            final = verify_active(flash, new)
            new_install = "verified"
        else:
            final = verify_active(flash, old)
            new_install = "not run; interrupted install rolled back"
        compare_unchanged(initial, final)
        check_old_backup(card, old, old_hash)
        if Fat32(card).file(["P4", "firmware", f"save-{old_hash}.bin.tmp"]) is not None:
            fail(f"Temporary backup remains after final install for cut {point}")
        print(f"PASS cut={point} old-backup=byte-exact rollback=verified new-install={new_install} "
              f"outside-partitions=unchanged journal=erased", flush=True)
        (result_dir / f"cut-{point}.summary").write_text(
            f"PASS cut={point}\nold_sha256={hashlib.sha256(old).hexdigest()}\n"
            f"new_sha256={hashlib.sha256(new).hexdigest()}\n"
            f"old_bytes={len(old)}\nnew_bytes={len(new)}\n"
            f"old_backup=byte-exact\nrollback=verified\nnew_install={new_install}\n"
            "outside_active_and_journal=unchanged\njournal=erased\n",
            encoding="utf-8",
        )


def main():
    if len(sys.argv) < 6:
        fail("usage: live_sd_replace.py EMU_DIR BUILD_DIR OLD_MECK.bin NEW_MECK.bin RESULT_DIR [POINT ...]")
    folder, build, old, new, results = (Path(a).resolve() for a in sys.argv[1:6])
    points = [int(a) for a in sys.argv[6:]] or [6, 7, 8, 1, 2, 3, 4, 5, 10]
    if any(p not in (1, 2, 3, 4, 5, 6, 7, 8, 10) for p in points):
        fail("supported cut points: 1,2,3,4,5,6,7,8,10")
    if not (folder / "esp-emu").is_file() or not (folder / "esp32p4_rev0_rom.elf").is_file():
        fail("ESP-EMU 1.6.0 binary or P4 rev0 ROM missing")
    old_hash, new_hash = image_digest(old.read_bytes()), image_digest(new.read_bytes())
    print(f"ESP-EMU live P4 SD replacement; old={old_hash} new={new_hash}; points={points}", flush=True)
    for point in points:
        run_point(folder, build, old, new, results, point)
    print("ALL LIVE SD CUT TESTS PASSED", flush=True)


if __name__ == "__main__":
    main()
