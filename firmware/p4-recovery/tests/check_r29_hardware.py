"""Verify the archived R2.9 incident signature, never opens a serial port.
PASS means that evidence is consistent, not that Meck booted successfully.
"""
from pathlib import Path
import ast, re, hashlib

root = Path(__file__).resolve().parents[1] / 'artifacts' / 'R2.9-live'
data = root / 'hardware'

def require(cond, msg):
    if not cond:
        raise ValueError(msg)

for row in (root/'SHA256SUMS').read_text().splitlines():
    digest, filename = row.split()
    require(hashlib.sha256((root/filename).read_bytes()).hexdigest()==digest, filename)

def ordered(s, tokens):
    i = 0
    for t in tokens:
        i = s.index(t, i) + len(t)

for tag in ('serial','repro','manual'):
    log=(data/f'r29-{tag}.log').read_text(encoding='utf-8')
    counts=ast.literal_eval(log.split(' final ')[-1])
    seq=['Boot check ok=1','ticket consumed, guest once','0.9.2-tft-at',
         'read 0x3) returned 0x107','esp32c6 init fail','filesystem mounted']
    if tag=='manual':
        seq += ['MANUAL HARD RESET','rst:0x1 (POWERON)']
    else:
        seq += ['sx1262 begin success','Meck NVS mesh_nvs init=0','freq=869.618',
                'WiFi companion OFF (pref)','Meck stack ready','R2.9 ui internal=',
                'Failed to allocate priv RX buffer','0x4ff0371d','rst:0xc (SW_CPU_RESET)']
        require(counts.get('dma')==60 and not counts.get('home'),tag+' DMA or home')
        require(log.count('Failed to allocate priv RX buffer')==2,'sample')
        if tag=='repro':
            elf_hash=(root/'MECK092.bin').read_bytes()[0xb0:0xd0].hex()
            symbols=(data/'decoded.txt').read_text()
            require(elf_hash in symbols,'ELF identity')
            for addr in re.findall(r'^0x[\da-f]{8}',symbols,re.M):
                require(addr in log,addr)
    ordered(log,seq+['R2: factory only','R2: recovery entered','P4 Recovery R2.9',
                     'Recovery lists verified Meck after reset'])
    require(log.count('ticket consumed')==1 and counts['recovery']==1,'one shot')
    print(tag, 'recovery OK, SDIO timeout, DMA failures',counts.get('dma','not reached'))
print('PASS archived evidence only. Meck failed both uninterrupted runs.')
