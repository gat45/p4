"""ESP-EMU only, WSL2. Execute Meck or an explicitly marked LVGL fault build."""
from pathlib import Path
import tempfile
import subprocess as sp
import sys
import hashlib

factory,app,mode=map(str,sys.argv[1:4])
assert mode in ('normal','freeze','baseline')
assert Path(factory).suffix=='.virtual'
image=bytearray(Path(factory).read_bytes())
blob=Path(app).read_bytes()
assert len(image)==0x1000000 and len(blob)<=0xd80000
assert hashlib.sha256(blob[:-32]).digest()==blob[-32:]
assert blob[-32:].hex().encode() in image[0x20000:0x1a0000]
assert blob[80:112].split(b'\0')[0]==b't-display-p4'
assert (b'EMU ONLY LVGL frozen' in blob)==(mode=='freeze')
image[0x1a0000:0x1a0000+len(blob)]=blob
with tempfile.TemporaryDirectory(dir=Path(factory).parent) as work:
    path=Path(work)/'meck.virtual'
    path.write_bytes(image)
    ef=Path(work)/'p4.efuse'
    sp.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],
           stdout=sp.DEVNULL,check=True)
    args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
          '--psram-size','32M','--net','user','--firmware',path,'--timeout','210s',
          '--i2c-dev','0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20']
    if mode!='baseline':
        args+=['--i2c-dev','0:0x20,fill=0']
    ready='Returned from app_main'
    home='R2: recovery entered'
    once='R2: ticket consumed, guest once'
    markers=[home,ready,once,'0.9.2-tft-at']
    if mode=='baseline':
        markers+=['assert failed: esp_pm_configure','Rebooting',home,ready]
    else:
        markers+=['Meck clock APB=100 floor=180','Meck: DFS enabled','Meck WDT armed 15000ms','lvgl_ui_task start']
        if mode=='freeze':
            markers+=['EMU ONLY LVGL frozen','Task watchdog got triggered','p4-guest-progress','Rebooting',home,ready]
        else:
            markers+=['meck_app_init: Meck stack ready','MeckUI: home screen loaded',ready]
    observed=[]
    sent=False
    with sp.Popen(args,stdin=sp.PIPE,stdout=sp.PIPE,stderr=sp.STDOUT) as proc:
        for raw in proc.stdout:
            line=raw.decode(errors='replace').strip()
            if 'cli::' in line:
                continue
            if any(t in line for t in markers+['rst:','task_wdt:', 'panic','assert failed']):
                print(line,flush=True)
                observed.append(line)
            if not sent and ready in line:
                proc.stdin.write(b'boot\n')
                proc.stdin.flush()
                sent=True
            elif sent and ready in line and (mode=='normal' or observed.count(home)==2):
                proc.terminate()
                break
    log='\n'.join(observed)
    pos=0
    for marker in markers:
        pos=log.index(marker,pos)+len(marker)
    assert log.count(once)==1 and log.count(home)==markers.count(home)
    if mode=='normal':
        assert 'panic' not in log and 'assert failed' not in log and 'task_wdt:' not in log
    print('PASS',mode,hashlib.sha256(blob).hexdigest())
