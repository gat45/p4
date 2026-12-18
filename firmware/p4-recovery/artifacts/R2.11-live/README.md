# R2.11-live | Meck 0.9.2 TFT ESP-AT

Offline build. Hardware Wi-Fi results pending. Only the two application
images are supplied. Existing factory (875632 / 917504 bytes) and meshtastic
(7840240 / 8257536 bytes) slots. Keep the existing bootloader, partition
table, data and C6 firmware. [Hashes](SHA256SUMS).

## Diagnosis

[Filtered R2.10 physical run](R210-filtered.log) shows 10 MHz and eight
CMD52 timeouts on CCCR IOR (0x03) immediately after enabling function 1.
This precedes the AT banner and Wi-Fi authentication. R2.9 failed later
during CMD53. No matching ticket found in [Meck](https://github.com/pelgraine/Meck-P4/issues).
[LILYGO #38](https://github.com/Xinyuan-LilyGO/T-Display-P4/issues/38)
concerns EN. The existing Meck callback already pulses EN. No new reset
sequence or C6 firmware change. [Launcher 3.1.0](https://github.com/bmorcelli/Launcher/blob/3.1.0/src/idf/idf_wifi_at.cpp)
reports IOR failures and retries ESSL setup. Meck retains its own driver.

R2.11 requests 400 kHz with internal pull-ups. This conservative clock
also applies to data and may reduce throughput. Retry the full F1 setup
up to ten times with 100 ms gaps. Do not retry AT commands. Limit banner
polls to 500 and ignore failed interrupt reads instead of clearing all flags.
Real wall time includes bus calls. Preserve PSRAM, NVS isolation and old
guest digests. Recovery only changes identity and the live guest catalog.

## Reproduction on Windows

Use prepared Meck TFT AT and brlive3 Ninja builds from R2.10 with the
RISC-V toolchain on PATH. Supply fresh output directories. If the guest
digest changes, review and update the live catalog before relinking.

```
python guest/build_at211.py <meck-source> <meck-build> <out>
python tests/at211_host.py <out> <host-c++>
python guest/relink_recovery211.py brlive3 <recovery-out>
```

Copy the two app images to this directory and run python tests/check_at211.py.
Mock tests cover delayed readiness, eight failures then a simulated success,
persistent read failures, never-ready, failed writes and LVGL PSRAM requests.
On hardware verify the actual clock, F1, AT identity, Wi-Fi association/IP,
LoRa RX, DMA, UI and reset to Recovery. F1 alone does not prove Wi-Fi.
