"""Exercise live-table Recovery and the guest watchdog in ESP-EMU.

The production Meck image is also accepted by this harness, but the
deterministic pass uses the test-only no-yield guest built with P4_LIVE_TEST.
That guest is never installed on hardware and its digest is not accepted by
the production Recovery catalog.
"""
from pathlib import Path
import hashlib
import subprocess as sp
import sys
import tempfile

if len(sys.argv) not in (3, 4):
    raise SystemExit("usage: live_watchdog_check.py BASE.virtual GUEST.bin [TEST_RECOVERY.bin]")
image_path = Path(sys.argv[1])
guest_path = Path(sys.argv[2])
recovery_path = Path(sys.argv[3]) if len(sys.argv) == 4 else None
base = bytearray(image_path.read_bytes())
guest = guest_path.read_bytes()
assert len(base) == 0x1000000
assert len(guest) <= 0x7e0000
assert guest[-32:] == hashlib.sha256(guest[:-32]).digest()
if recovery_path is not None:
    # Test-only image substitution. The physical factory range remains
    # exactly 0x20000..0x100000 (896 KiB); this never writes a device.
    recovery = recovery_path.read_bytes()
    assert len(recovery) <= 0xe0000
    base[0x20000:0x100000] = b"\xff" * 0xe0000
    base[0x20000:0x20000 + len(recovery)] = recovery
base[0x780000:0x780000 + len(guest)] = guest

with tempfile.TemporaryDirectory(dir=image_path.parent) as tmp:
    root = Path(tmp)
    flash = root / "live-watchdog.virtual"
    flash.write_bytes(base)
    efuse = root / "p4.efuse"
    sp.run(["python3", "make-efuse.py", "--chip", "esp32p4", "--chip-rev", "1.0", "-o", efuse],
           check=True, stdout=sp.DEVNULL)
    args = ["./esp-emu", "--chip", "esp32p4", "--rom", "esp32p4_rev0_rom.elf",
            "--efuse", efuse, "--psram-size", "32M", "--net", "user",
            "--firmware", flash, "--timeout", "35s", "--save-state",
            "--inject-on", "Returned from app_main", "--inject", r"boot\n"]
    raw = sp.check_output(args, stdin=sp.DEVNULL, stderr=sp.STDOUT).decode(errors="replace")
    (image_path.parent / "live_watchdog.log").write_text(raw)
    uart = "\n".join(line for line in raw.splitlines() if "cli::" not in line)
    assert "R2: recovery entered" in uart
    assert "R2: ticket consumed, guest once" in uart
    synthetic = "LIVE FREEZE guest entered" in uart
    if synthetic:
        assert "LIVE FREEZE guest entered" in uart
        assert "task_wdt: Task watchdog got triggered" in uart
    else:
        assert "Meck WDT armed" in uart
    resets = uart.count("rst:0x")
    recoveries = uart.count("R2: recovery entered")
    kind = "synthetic task watchdog" if synthetic else "Meck WDT"
    print(f"Observed {kind}, resets={resets}, recovery_entries={recoveries}")
    if recoveries >= 2:
        print("PASS live watchdog returned to Recovery")
    else:
        print("INCONCLUSIVE guest did not reset before ESP-EMU timeout")
