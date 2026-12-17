"""Relink a private, isolated ESP-EMU factory variant with one extra allowed guest."""
from pathlib import Path
import tempfile
import json
import subprocess
import sys
import shutil

here = Path(__file__).resolve().parent
build, guest, out = (Path(arg).resolve() for arg in sys.argv[1:4])
if out.exists():
    raise ValueError("New output directory required")
with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
    root = Path(tmp)
    proj = root/'src'
    shutil.copytree(here.parent/'main',proj/'main',ignore=shutil.ignore_patterns('storage.hpp'))
    shutil.copytree(here.parent/'bootloader_components',proj/'bootloader_components')
    subprocess.run([sys.executable,str(here/'r2_images.py'),'catalog',str(guest),str(proj/'main/storage.hpp')],check=True)
    if sys.argv[4:] in (['--cuts'],['--cuts','--sd']):
        subprocess.run([sys.executable,str(here/'cut_build.py'),str(proj/'main'),str(guest),*sys.argv[5:]],check=True)
    if sys.argv[4:]==['--tickets']:
        subprocess.run([sys.executable,str(here/'ticket_faults.py'),str(proj/'main')],check=True)
    item = next(c for c in json.loads((build/'compile_commands.json').read_text())
                if Path(c['file']).name=='main.cpp' and Path(c['file']).parent.name=='main')
    compiler = item['command'].split(' -o ')[0]
    obj = root/'guest-catalog.obj'
    subprocess.run(compiler + f' -o "{obj}" -c "{proj / "main/main.cpp"}"', cwd=build,check=True)
    link = json.loads(subprocess.check_output(
        ['ninja','-t','compdb','-x','CXX_EXECUTABLE_LINKER__p4-recovery.2eelf_'],cwd=build))[0]
    cmd = link['command'].split(' && ')[1].split(' -o p4-recovery.elf')[0]
    compiler, args = cmd.split(' ',1)
    args = args.replace((build/'p4-recovery.map').as_posix(),(root/'guest.map').as_posix())
    if 'p4-recovery.map' in args or ' -o ' in args:
        raise ValueError("Unexpected output path")
    rsp = root/'link.rsp'
    rsp.write_text('"'+obj.as_posix()+'" '+args.replace('\\','/'),encoding='utf-8')
    elf = root/'guest.elf'
    subprocess.run([compiler,'@'+str(rsp),'-o',str(elf)],cwd=build,check=True)
    for path in ('bootloader/bootloader.bin','partition_table/partition-table.bin','ota_data_initial.bin'):
        (root/path).parent.mkdir(exist_ok=True)
        shutil.copyfile(build/path,root/path)
    app = root/'p4-recovery.bin'
    subprocess.run([sys.executable,'-m','esptool','--chip','esp32p4','elf2image',
        '--flash_mode','dio','--flash_freq','80m','--flash_size','16MB',
        '--elf-sha256-offset','0xb0','--min-rev-full','100','--max-rev-full','199',
        '-o',str(app),str(elf)],check=True)
    assert guest.read_bytes()[-32:].hex().encode() in app.read_bytes()
    assert guest.read_bytes()[-32:].hex().encode() not in (build/'p4-recovery.bin').read_bytes()
    subprocess.run([sys.executable,str(here/'r2_images.py'),'images',str(guest),str(out),str(root)],check=True)
