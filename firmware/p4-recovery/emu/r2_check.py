"""Run from the ESP-EMU directory in WSL2. All writes are disposable."""
from pathlib import Path
import tempfile
import subprocess
import sys
import shutil

folder, stock = map(Path,sys.argv[1:3])
factory='R2: factory only'
home='R2: recovery entered'
ready='Returned from app_main()'
once='R2: ticket consumed, guest once'
guest=['R2 TEST pending','R2 TEST confirmed VALID','R2 TEST deliberate abort','abort() was called']
def run(name,expected,inject=False,stop=None):
    base=stock if name=='stock' else folder/(name+'.virtual')
    assert base.suffix=='.virtual' and base.stat().st_size==0x1000000
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        path=Path(temp)/'image.virtual'
        shutil.copyfile(base,path)
        efuse=Path(temp)/'p4.efuse'
        subprocess.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',efuse],
                       stdout=subprocess.DEVNULL,check=True)
        args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',efuse,
              '--psram-size','32M','--net','user','--firmware',path,'--timeout','15s']
        if stop:
            args+=['--exit-on',stop]
        # ESP-EMU rearms --inject-on after reset. Send only once via stdin.
        with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT) as proc:
            sent=False
            lines=[]
            for line in proc.stdout:
                lines.append(line)
                if inject and not sent and ready.encode() in line:
                    proc.stdin.write(b'boot\n')
                    proc.stdin.flush()
                    sent=True
            log=b''.join(lines).decode(errors='replace')
        (folder/(name+'.log')).write_text(log)
        uart='\n'.join(line for line in log.splitlines() if 'cli::' not in line)
        events=[line.strip() for line in uart.splitlines() if any(token in line for token in
                [factory,home,ready,once,'R2 TEST','abort() was called','rst:','No bootable','Boot refused'])]
        print(name,*events,sep='\n  ',flush=True)
        pos=0
        for token in expected:
            pos=uart.index(token,pos)+len(token)
        for token in [home,once,'R2 TEST','abort() was called',factory]:
            if uart.count(token)!=sum(token in s for s in expected):
                raise ValueError((name,token,'unexpected count'))
        if 'unexpected relaunch' in uart or 'Layout mismatch' in uart:
            raise ValueError(name)
        print('PASS',name,flush=True)

run('crash',[factory,home,ready,once,*guest,factory,home,ready],True)
for name in ['valid','spent','torn','cold','badcrc']:
    run(name,[factory,home,ready],stop=ready)
run('damaged',[factory,'No bootable app partitions'],stop='No bootable app partitions')
run('stock',[factory,home,ready,'Boot refused'],True,'Boot refused')
