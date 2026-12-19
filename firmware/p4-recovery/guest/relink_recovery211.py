"""Relink only the production live Recovery from the prepared brlive3 build."""
from pathlib import Path
import json, subprocess, sys, tempfile
project = Path(__file__).resolve().parents[1]
build, out = [Path(p).resolve() for p in sys.argv[1:]]
if out.exists(): raise SystemExit("use a new output directory")
with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
    root = Path(tmp)
    commands = json.loads((build / "compile_commands.json").read_text(encoding="utf-8"))
    item = next(c for c in commands
                if Path(c["file"]).name == "main.cpp"
                and Path(c["file"]).parent.name == "main")
    if "P4_LIVE_TABLE=1" not in item["command"] or "P4_LIVE_TEST=1" not in item["command"]:
        raise SystemExit("selected build is not the isolated P4_LIVE_TABLE/P4_LIVE_TEST build")
    compiler = item["command"].split(" -o ", 1)[0]
    compiler = compiler.replace('-DP4_LIVE_TEST=1','')
    desc = next(c for c in commands if Path(c["file"]).name=="esp_app_desc.c")
    dc = desc["command"].split(" -o ")[0].replace("0.2.5-tft","0.2.11-tft")
    assert "0.2.11-tft" in dc
    subprocess.run(dc+f' -o "{root}/desc.obj" -c "{desc["file"]}"',cwd=build,check=True)
    obj = root / "main.obj"
    subprocess.run(
        compiler + f' -o "{obj}" -c "{project / "main/main.cpp"}"',
        cwd=build, check=True,
    )

    link = json.loads(subprocess.check_output(
        ["ninja", "-t", "compdb", "-x", "CXX_EXECUTABLE_LINKER__p4-recovery.2eelf_"],
        cwd=build,
    ))[0]
    cmd = link["command"].split(" && ", 1)[1].split(" -o p4-recovery.elf", 1)[0]
    linker, args = cmd.split(" ", 1)
    args = args.replace((build / "p4-recovery.map").as_posix(), (root / "live.map").as_posix())
    if "p4-recovery.map" in args or " -o " in args:
        raise SystemExit("unexpected link output path")
    rsp = root / "live-link.rsp"
    rsp.write_text('"'+(root/'desc.obj').as_posix()+'" '+'"' + obj.as_posix() + '" ' + args.replace("\\", "/"), encoding="utf-8")
    elf = root / "live.elf"
    subprocess.run([linker, "@" + str(rsp), "-o", str(elf)], cwd=build, check=True)

    out.mkdir(parents=True)
    app = out / "p4-recovery.bin"
    subprocess.run([
        sys.executable, "-m", "esptool", "--chip", "esp32p4", "elf2image",
        "--flash_mode", "dio", "--flash_freq", "80m", "--flash_size", "16MB",
        "--elf-sha256-offset", "0xb0", "--min-rev-full", "100", "--max-rev-full", "199",
        "-o", str(app), str(elf),
    ], check=True)
    if app.stat().st_size > 0xe0000:
        raise SystemExit(f"Recovery exceeds factory partition: {app.stat().st_size} bytes")
print(f"Built production Recovery: {app} ({app.stat().st_size} bytes)")
