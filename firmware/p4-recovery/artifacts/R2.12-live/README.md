# R2.12 TFT | Meck 0.9.2 Wi-Fi and Recovery

**19 December 2026. Built and tested on the host. No R2.12 hardware run yet.**
The files are two application images for the existing R2 live layout.
Keep the installed bootloader, partition table, data partitions and C6 firmware.
No merged image. [Full-file SHA-256](SHA256SUMS).

| Image | Existing slot | Size | Slot limit |
|---|---|---:|---:|
| p4-recovery.bin | factory at 0x20000 | 875,712 | 917,504 |
| MECK092.bin | meshtastic at 0x780000 | 7,836,752 | 8,257,536 |

The guest retains its upstream version string 0.9.2-tft-at. Check the exact
length and digest. Recovery also accepts the R2.8 through R2.11 guest hashes.

## Evidence and scope

[Two R2.11 board runs, filtered](R211-filtered.log) show the same sequence.
The card enumerated at 400 kHz. A CMD52 read of IOR (3) timed out after IOE,
then nine reads of IOE (2) timed out. This was before SD mount and before IP
association. The Wi-Fi preference or credentials also prevented automatic
connection. The firmware does not change those preferences.

The BQ27220 identified itself but three setup attempts timed out on each run.
Meck then reported DC and FCC both 1000 mAh. The actual seal status was not
logged. [TI SLUUBD4A sections 2.2.21 and 2.27, and the configuration example](https://www.ti.com/lit/ug/sluubd4a/sluubd4a.pdf)
describe access requirements, readiness and timing. Section 2.2.21 specifies
at least two seconds before reading the flag, while the example mentions one
second. The failed boot writes took about 1.36 s each.

### Source checks

- GitHub and web searches on 2026-12-19 covered Meck, T-Display-P4, ESP-IDF,
  ESP-Hosted, ESP-AT, ESSL and TI. The [four indexed Meck tickets](https://github.com/pelgraine/Meck-P4/issues?q=is%3Aissue)
  (#9, #12, #15, #21) gave no direct fix. The public forks API returned two
  forks. Compared the untruncated default branch trees and file identities.
  [Meck](https://github.com/pelgraine/Meck-P4/tree/6034ffa69de65f69433ae380f08d7cd0ae122f02)
  and [zmilinkov](https://github.com/zmilinkov/Meck-P4/tree/eb3baaa16c94a4403279fa5b52551761a45dd6c2)
  have identical hardware_sdio.cpp, esp_at.cpp, bq27220xxxx.cpp and
  SerialC6WiFiInterface.cpp. The local baseline matches after normalizing line
  endings. [Quency-D](https://github.com/Quency-D/Meck-P4/tree/df344b8cbddd273f0941fc9ad8c55818c1e4b07a)
  has no corresponding non-debug files under those names.
- [Espressif ESSL](https://github.com/espressif/idf-extra-components/blob/master/esp_serial_slave_link/essl_sdio.c)
  reads IOE and IOR before enabling function 1. The [AT example](https://github.com/espressif/esp-at/blob/master/examples/at_sdio_host/ESP32/components/sdio_host/sdio_host_transport.c)
  also writes IOR. R2.12 treats readiness as read-only and bounds polling.
- [SDMMC clock control](https://docs.espressif.com/projects/esp-idf/en/v5.5/esp32p4/api-reference/peripherals/sdmmc_host.html),
  [shared slots #16771](https://github.com/espressif/esp-idf/issues/16771)
  and [reinitialization #17889](https://github.com/espressif/esp-idf/issues/17889)
  inform the driver changes. [ESP-Hosted #240](https://github.com/espressif/esp-hosted-mcu/issues/240#issuecomment-6451429332)
  describes a different CMD53 fault after reset. The local SDK source already
  resets SDMMC early. Log IDSTS for comparison. No forced system reset.
  [LilyGO #38](https://github.com/Xinyuan-LilyGO/T-Display-P4/issues/38)
  and [#39](https://github.com/Xinyuan-LilyGO/T-Display-P4/issues/39)
  report other configurations. None establishes a cause on this TFT.

## Changes and limitations

- [Slot 1](../../guest/sdio212.inc) gets a temporary APB lock and continuous
  card clock through the AT probe. First request 4-bit/20 MHz, then retry
  enumeration once at 1-bit/400 kHz. Actual clock and width are logged.
  The fallback prioritizes diagnostics over throughput. No second EN pulse.
  The normal Meck startup pulse remains. No global SDMMC teardown.
- [Function 1 and gauge](../../guest/r212.hpp) preserve other enable bits,
  check 512-byte block sizes, and validate gauge readings. A valid AT/OK
  exchange is required before binding Wi-Fi. Runtime recovery checks the link
  without resetting the shared controller. A hard transport failure may
  require restarting Meck. No automatic network selection or new credentials.
- Gauge boot setup is read-only after device identification. No automatic
  unseal, calibration, temperature-mode or sleep-threshold programming.
  Existing gauge settings remain in force, including any incorrect settings.
  SEC, busy state, DC, FCC, voltage and SOC are visible in diagnostics.
  Sensor accuracy and the actual temperature configuration remain unverified.

## Build and verification

Used the existing Windows E: TFT AT and brlive3 Ninja build trees with
ESP-IDF 5.5.6 (local a45de8cc-dirty). This is an incremental application
relink. Use fresh output directories. From firmware/p4-recovery run

```
python guest/build_at212.py <meck-source> <meck-build> <out>
python tests/handshake212.py <out> <host-c++>
g++ -std=c++17 tests/at212_host.cpp -o at212
g++ -std=c++17 tests/slot212_host.cpp -o slot212
```

Run both host executables. If rebuilding, review the new guest hash and
size against main/storage.hpp before the Recovery relink.

```
python guest/relink_recovery212.py brlive3 <recovery-out>
python tests/check_at212.py
```

The last check targets the published artifacts. Host checks passed for
six handshake cases, delayed readiness, bad block readback, 100 simulated
failures, DMA and lock cleanup, shared-slot refusal and invalid/busy gauges.
ELF checks confirmed LVGL PSRAM wrappers, NVS isolation and no linked
automatic gauge calibration. Mocks do not establish radio or gauge behavior.

On hardware verify enumeration, F1, AT_OK, Wi-Fi preference and DHCP separately.
Check the microSD mount, gauge status and mV, LoRa RX, DMA and return to Recovery.
