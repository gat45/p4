"""WSL2, ESP-EMU 1.6.0. Only operates on temporary virtual images."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

folder,guest_path=map(Path,sys.argv[1:3])
guest=guest_path.read_bytes()
assert guest[80:93]==b'confirm-crash' and hashlib.sha256(guest[:-32]).digest()==guest[-32:]
assert 65536<len(guest)<0xd0000
slot=0x1a0000
ready='Returned from app_main'
home='R2: recovery entered'
once='R2: ticket consumed, guest once'

def simulate(root, image, cmd, stop, name):
    f=root/'copy.virtual'
    f.write_bytes(image)
    ef=root/(name+'.efuse')
    subprocess.run(['python3','make-efuse.py','--chip','esp32p4','--chip-rev','1.0','-o',ef],
                   check=True,stdout=subprocess.DEVNULL)
    args=['./esp-emu','--chip','esp32p4','--rom','esp32p4_rev0_rom.elf','--efuse',ef,
          '--psram-size','32M','--net','user','--firmware',f,'--timeout','30s','--save-state']
    if stop:
        args+=['--exit-on',stop]
    lines=[]
    with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as p:
        sent=False
        for line in p.stdout:
            lines.append(line)
            if not sent and ready.encode() in line:
                p.stdin.write((cmd+'\n').encode())
                p.stdin.flush()
                sent=True
    raw=b''.join(lines).decode(errors='replace')
    (folder/(name+'.log')).write_text(raw)
    uart='\n'.join(l for l in raw.splitlines() if 'cli::' not in l)
    print(name,*[l for l in uart.splitlines() if any(t in l for t in
          ('R2:', 'TEST ', 'CUT READY','task_wdt:', 'Rebooting','rst:','Returned from app_main'))],
          sep='\n  ',flush=True)
    assert sent and home in uart and (not stop or stop in uart),name
    if cmd!='boot':
        assert once not in uart and uart.count(home)==1
    data=f.read_bytes()
    assert len(data)==len(image)==0x1000000
    return data,uart

with tempfile.TemporaryDirectory(dir=folder) as temp:
    root=Path(temp)
    base=bytearray((folder/'empty.virtual').read_bytes())
    base[0xf30000:0xf30000+len(guest)]=guest
    for i in range(1,6):
        cut,_=simulate(root,base,'cut'+str(i),'CUT READY '+str(i),'cut'+str(i))
        n=[0,0,0,65536,len(guest),len(guest)][i]
        assert cut[slot:slot+n]==guest[:n] and cut[slot+n:0xf20000]==base[slot+n:0xf20000]
        for lo,hi in [(0,0x12000),(0x13000,slot),(0xf20000,0x1000000)]:
            assert cut[lo:hi]==base[lo:hi]
        record=cut[0x12000:0x12044]
        assert record[4:36]==guest[-32:] and hashlib.sha256(record[:36]).digest()==record[36:]
        restored,_=simulate(root,cut,'cut0','TEST verified','resume'+str(i))
        assert restored[slot:slot+len(guest)]==guest
        assert restored[0x12000:slot]==base[0x12000:slot]
        print('PASS cut',i,'bytes',n,'verified after cold start',flush=True)
    _,log=simulate(root,restored,'boot',None,'freeze')
    pos=0
    for token in [home,once,'R2 TEST confirmed VALID','WDT TEST healthy','WDT TEST frozen',
                  'Task watchdog got triggered','p4-guest-progress','Rebooting',home,ready]:
        pos=log.index(token,pos)+len(token)
    assert log.count(home)==2 and log.count(once)==1
    print('PASS confirmed guest freeze and return')
