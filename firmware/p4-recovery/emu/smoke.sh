#!/usr/bin/env bash
# Run from the isolated esp-emu directory. No hardware ports are used.
set -euo pipefail
export HOME="$PWD" TMPDIR="$PWD" PYTHONDONTWRITEBYTECODE=1
python3 make-efuse.py --chip esp32p4 --chip-rev 1.0 -o rev1.virtual.efuse
common=(--chip esp32p4 --rom esp32p4_rev0_rom.elf --efuse rev1.virtual.efuse
  --psram-size 32M --net user --i2c-dev 0:0x20,fill=0 --i2c-dev 1:0x28,fill=0,reg=0x00=0x80
  --inject-on 'Returned from app_main' --inject 'list\n'
  --inject-on 'No verified application' --inject 'boot\n')
./esp-emu "${common[@]}" --i2c-dev 0:0x68,fill=0 --firmware r12.virtual --timeout 12s \
  --exit-on 'Boot refused by recovery' </dev/null > checks.log 2>&1
for value in 'chip revision: v1.0' 'Found 32MB PSRAM' 'App version:      0.2.1-tft' 'TFT unavailable' 'No verified application' '^Boot refused by recovery'; do
  grep -m1 "$value" checks.log
done
if [[ "${1:-}" != --panel ]]; then exit 0; fi
./esp-emu "${common[@]}" --firmware panel.virtual --timeout 6s \
  --i2c-dev 0:0x68,width=2,fill=0,reg=0xf32d=0x10,reg=0xf32e=0x01,reg=0xf32f=0x20 \
  --cosim-tcp 127.0.0.1:5595 </dev/null > dsi.log 2>&1 &
pid=$!
python3 esp-emulator-1.6.0/tools/cosim-tcp.py 5595 dsi-view --out dsi.png > view.log 2>&1
wait "$pid"
grep 'EMU ONLY' dsi.log
grep 'InitHi8561Touch success' dsi.log
grep 'stream on: 540x1168' view.log
grep '^dsi.png: 540x1168' view.log
