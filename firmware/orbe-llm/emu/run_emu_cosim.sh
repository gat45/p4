#!/usr/bin/env bash
# Lance ESP-EMU avec la carte co-simulée ORBE (XL9535 + ES8311 + I2S WAV)
# et injecte une séquence : prompt libre, sampling, multi-tours, reset,
# minGRU vers TTS, outils, aide. Usage : run_emu_cosim.sh [firmware.virtual] [prefixe_sortie]
set -u
EMU_DIR=${EMU_DIR:-/mnt/e/P4-1217/emu-P4}
TOOLS=${ESP_EMU_TOOLS:-$EMU_DIR/esp-emulator-1.6.0/tools}
BOARD=$(cd "$(dirname "$0")" && pwd)/cosim_orbe_board.py
FW=${1:-$EMU_DIR/orbe_features_1218d.virtual}
OUT=${2:-$EMU_DIR/orbe_cosim}
cd "$EMU_DIR" || exit 1
rm -f "${OUT}.log" "${OUT}_board.log" "${OUT}.wav"
ESP_EMU_TOOLS="$TOOLS" python3 "$BOARD" 5593 --wav "${OUT}.wav" > "${OUT}_board.log" 2>&1 &
board=$!
sleep 0.2
./esp-emu --chip esp32p4 --rom esp32p4_rev0_rom.elf --efuse rev1.virtual.efuse \
  --psram-size 32M --net user --firmware "$FW" --cosim-tcp 127.0.0.1:5593 \
  --inject-on "prompt> " --inject 'Le chien\n' \
  --inject-on "turn 2 done" --inject '/sample 0.8 20 Le petit chat\n' \
  --inject-on "turn 3 done" --inject 'Et le chat ?\n' \
  --inject-on "turn 4 done" --inject '/mingru Le petit chat\n' \
  --inject-on "mingru gen" --inject '/tools\n' \
  --inject-on "lang_main: tools:" --inject '/help\n' \
  --inject-on "commands:" --inject '/reset\n' \
  --exit-on "reset: ctx=0" \
  --timeout 70s > "${OUT}.log" 2>&1
rc=$?
wait "$board" 2>/dev/null
exit $rc
