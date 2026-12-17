"""Build a separate emulator-only image with a simulated panel identity.
Run in a trusted, configured Windows Ninja build. No source or target binary is replaced.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

build = Path(sys.argv[1]).resolve()
out = Path(sys.argv[2]).resolve()
if out.exists() or out.suffix != '.virtual':
    raise ValueError('Specify a new .virtual file')
verified = Path(__file__).with_name('assemble.py')
with tempfile.TemporaryDirectory(dir=out.parent) as temp:
    root = Path(temp)
    initial = root / 'factory.virtual'
    subprocess.run([sys.executable, str(verified), str(build), str(initial)], check=True)
    compile_item = next(c for c in json.loads((build/'compile_commands.json').read_text())
                        if Path(c['file']).name == 'hi8561.cpp')
    orig = Path(compile_item['file'])
    src = orig.read_text(encoding="utf-8")
    reason = 'auto buffer = GetDeviceId();'
    if src.count(reason) != 1:
        raise ValueError("Check driver before using this harness")
    panel = root/'mock.cpp'
    panel.write_text(src.replace(reason, 'auto buffer = kDeviceId; printf("EMU ONLY: HI8561 ID simulated\\\\n");'.replace('\\\\n','\\n')), encoding='utf-8')
    flags = compile_item['command'].split(' -o ')[0]
    obj = root/'panel.obj'
    subprocess.run(flags + f' -I"{orig.parent}" -o "{obj}" -c "{panel}"', cwd=build, check=True)
    objects=[obj]
    if sys.argv[3:] in (['--touch'], ['--migration']):
        samples = 'migration_samples.hpp' if sys.argv[3]=='--migration' else 'touch_samples.hpp'
        commands=json.loads((build/'compile_commands.json').read_text())
        for name in ('hi8561_touch.cpp','main.cpp'):
            item=next(c for c in commands if Path(c['file']).name==name and
                      (name!='main.cpp' or Path(c['file']).parent.name=='main'))
            source=Path(item['file'])
            code=source.read_text(encoding='utf8')
            if name=='main.cpp':
                anchor='#include "ui.hpp"'
                assert code.count(anchor)==1
                code=code.replace(anchor,anchor+'\n'+Path(__file__).with_name(samples).read_text())
            else:
                start=code.index('bool Hi8561Touch::GetSingleTouchPoint')
                anchor='bus_->WriteRead(buffer, 6, buffer_2.data(), buffer_2.size())'
                assert anchor in code[start:]
                code='extern "C" bool emu_sample(unsigned char *);\n'+code[:start]+code[start:].replace(
                    anchor,'((void)buffer, emu_sample(buffer_2.data()))',1)
            unit=root/name
            unit.write_text(code,encoding='utf8')
            extra=root/(name+'.obj')
            flags=item['command'].split(' -o ')[0]
            subprocess.run(flags+f' -I"{source.parent}" -o "{extra}" -c "{unit}"',cwd=build,check=True)
            objects.append(extra)
    link = json.loads(subprocess.check_output(
        ['ninja','-t','compdb','-x','CXX_EXECUTABLE_LINKER__p4-recovery.2eelf_'],cwd=build))[0]
    cmd = link['command'].split(' && ')[1].split(' -o p4-recovery.elf')[0]
    compiler, args = cmd.split(' ',1)
    args = args.replace((build/'p4-recovery.map').as_posix(),(root/'panel.map').as_posix())
    if 'p4-recovery.map' in args or ' -o ' in args:
        raise ValueError('Unexpected linker output')
    rsp = root/'panel.rsp'
    rsp.write_text(''.join(f'"{item.as_posix()}" ' for item in objects)+args.replace('\\','/'),encoding='utf-8')
    elf = root/'panel.elf'
    subprocess.run([compiler, '@'+str(rsp),'-o',str(elf)],cwd=build,check=True)
    app = root/'panel.bin'
    subprocess.run([sys.executable,'-m','esptool','--chip','esp32p4','elf2image',
        '--flash_mode','dio','--flash_freq','80m','--flash_size','16MB',
        '--elf-sha256-offset','0xb0','--min-rev-full','100','--max-rev-full','199',
        '-o',str(app),str(elf)],check=True)
    image = bytearray(initial.read_bytes())
    payload = app.read_bytes()
    if len(payload)>0x180000 or b'EMU ONLY: HI8561' not in payload:
        raise ValueError('Unexpected test build')
    image[0x20000:0x1a0000] = payload.ljust(0x180000,b'\xff')
    with out.open('xb') as f:
        f.write(image)
    print('Emulator-only panel mock created.')
