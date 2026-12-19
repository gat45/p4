"""Offline acceptance checks. No serial or firmware writes."""
from pathlib import Path
import hashlib
root = Path(__file__).resolve().parents[1] / 'artifacts'
def read(name, limit, version):
    data = (root/'R2.14-live'/name).read_bytes()
    assert len(data) <= limit and data[0] == 0xe9 and data[23] == 1
    assert data[48:80].split(b'\0')[0] == version
    assert hashlib.sha256(data[:-32]).digest() == data[-32:]
    assert hashlib.sha256(data).hexdigest()+'  '+name in (root/'R2.14-live/SHA256SUMS').read_text().splitlines()
    return data

guest = read('MECK092.bin',0x7e0000,b'0.9.2-tft-at')
recovery = read('p4-recovery.bin',0xe0000,b'0.2.14-tft')
for token in [b'R2.14 SDIO AT verified attempt=',b'R2.14 SDIO before IOE',b'R2.14 SDIO F1 ready=', b'R2.14 SDIO requested_khz=', b'R2.14 BQ read-only',b'R2.14 SDIO banner=',b'R2.14 WiFi server=',b'after-home',b'R2.14 %s internal=',b'mesh_nvs',b'Meck WDT armed']:
    assert token in guest, token
for token in [b'enter config update mode timeout',b'meck_battery_calibrate: start',b'ESP-Hosted starting', b'ESP Hosted : Host chip_ip']:
    assert token not in guest, token
for image in [guest,(root/'R2.13-live/MECK092.bin').read_bytes(),(root/'R2.12-live/MECK092.bin').read_bytes(),(root/'R2.11-live/MECK092.bin').read_bytes(),(root/'R2.10-live/MECK092.bin').read_bytes(),(root/'R2.9-live/MECK092.bin').read_bytes(),(root/'R2.8-live/MECK092.bin').read_bytes()]:
    assert image[-32:].hex().encode() in recovery
assert b'7dd860568b92a68cf93714113dbcfe5ef76602ea5b52e9b6246c48bf3cc9d0ca' in recovery
for forbidden in [b'TEST Boot stage',b'fd5fb0f2920ac9875a18c4ecde2d1a5452b61ff277802449dcd6131ca025130b']:
    assert forbidden not in recovery
assert b'Recovery   R2.14' in recovery and b'7,875 Mio' in recovery
print('PASS AT-only markers, NVS, WDT, firmware descriptors, SHA, catalog, TFT labels, slot sizes')
