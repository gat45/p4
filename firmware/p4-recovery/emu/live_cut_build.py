"""Build a disposable R2.6-live Recovery with deterministic SD/OTA cut hooks.

All generated files live under the caller-supplied E: output directory.  The
source tree, catalog and production firmware are never modified.
"""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile

here = Path(__file__).resolve().parent
project = here.parent
if len(sys.argv) != 4:
    raise SystemExit("usage: live_cut_build.py BUILD_DIR ALLOWLISTED_GUEST.bin NEW_OUTPUT_DIR")

build, guest, out = (Path(arg).resolve() for arg in sys.argv[1:])
if out.exists():
    raise SystemExit(f"output already exists: {out}")
if not (build / "compile_commands.json").is_file():
    raise SystemExit(f"missing compile database: {build}")
if not guest.is_file():
    raise SystemExit(f"missing test payload: {guest}")

with tempfile.TemporaryDirectory(dir=out.parent, prefix="live-cut-src-") as tmp:
    root = Path(tmp)
    copied = root / "src"
    shutil.copytree(project / "main", copied / "main")
    shutil.copytree(project / "bootloader_components", copied / "bootloader_components")
    subprocess.run(
        [sys.executable, str(here / "cut_build.py"),
         str(copied / "main"), str(guest), "--sd"],
        check=True,
    )

    commands = json.loads((build / "compile_commands.json").read_text(encoding="utf-8"))
    item = next(c for c in commands
                if Path(c["file"]).name == "main.cpp"
                and Path(c["file"]).parent.name == "main")
    if "P4_LIVE_TABLE=1" not in item["command"] or "P4_LIVE_TEST=1" not in item["command"]:
        raise SystemExit("selected build is not the isolated P4_LIVE_TABLE/P4_LIVE_TEST build")
    compiler = item["command"].split(" -o ", 1)[0]
    obj = root / "main-cut.obj"
    subprocess.run(
        compiler + f' -o "{obj}" -c "{copied / "main/main.cpp"}"',
        cwd=build, check=True,
    )

    link = json.loads(subprocess.check_output(
        ["ninja", "-t", "compdb", "-x", "CXX_EXECUTABLE_LINKER__p4-recovery.2eelf_"],
        cwd=build,
    ))[0]
    cmd = link["command"].split(" && ", 1)[1].split(" -o p4-recovery.elf", 1)[0]
    linker, args = cmd.split(" ", 1)
    args = args.replace((build / "p4-recovery.map").as_posix(), (root / "live-cut.map").as_posix())
    if "p4-recovery.map" in args or " -o " in args:
        raise SystemExit("unexpected link output path")
    rsp = root / "live-cut-link.rsp"
    rsp.write_text('"' + obj.as_posix() + '" ' + args.replace("\\", "/"), encoding="utf-8")
    elf = root / "live-cut.elf"
    subprocess.run([linker, "@" + str(rsp), "-o", str(elf)], cwd=build, check=True)

    out.mkdir(parents=True)
    for path in ("bootloader/bootloader.bin", "partition_table/partition-table.bin",
                 "ota_data_initial.bin"):
        dest = out / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(build / path, dest)
    app = out / "p4-recovery.bin"
    subprocess.run([
        sys.executable, "-m", "esptool", "--chip", "esp32p4", "elf2image",
        "--flash_mode", "dio", "--flash_freq", "80m", "--flash_size", "16MB",
        "--elf-sha256-offset", "0xb0", "--min-rev-full", "100", "--max-rev-full", "199",
        "-o", str(app), str(elf),
    ], check=True)
    if app.stat().st_size > 0xe0000:
        raise SystemExit(f"test Recovery exceeds factory partition: {app.stat().st_size} bytes")
print(f"Built isolated live cut-test Recovery: {app} ({app.stat().st_size} bytes)")
