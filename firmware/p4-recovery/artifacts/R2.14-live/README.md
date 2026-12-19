# R2.14 TFT | P4 SDIO startup and Recovery

19 December 2026. **Host tests only.** No board access, C6 update, bootloader
or partition table in this package. The existing live R2 layout is required.

| Application | Existing slot | Bytes | Spare bytes |
|---|---|---:|---:|
| [Meck 0.9.2 TFT Wi-Fi](MECK092.bin) | meshtastic 0x780000 | 7837360 | 420176 |
| [Recovery R2.14](p4-recovery.bin) | factory 0x20000 | 875936 | 41568 |

[SHA-256](SHA256SUMS) and [host checks](host-results.txt). The catalog
retains the Meck R2.8 through R2.13 digests and the Orbe Voice entry from
gat45/p4 eb82dc2. Meck retains its upstream descriptor 0.9.2-tft-at.
An older Recovery will not recognize the new Meck digest.

## Diagnosis

[Two R2.13 board runs](R213-sdio.log) show successful four-line enumeration
at 20000 kHz, initial IOE=00 IOR=00, IOE echo=02, then 0x107 on CMD52 read
of CCCR 0x03. The second probe starts with IOR=02 before IOE, succeeds
at 400 kHz on one line and gets an AT reply. [R2.11](../R2.12-live/R211-filtered.log)
also timed out on 0x03 on the first attempt at 400 kHz. A frequency-only
explanation fails to account for that run. Re-enumeration, elapsed time,
bus width and clock all changed in R2.13.

The [IDF CMD52 path](https://github.com/espressif/esp-idf/blob/v5.5.6/components/sdmmc/sdmmc_io.c#L257-L306)
returns the command error. A timeout does not mean IOR returned zero.
[Espressif documents the command and data phases](https://docs.espressif.com/projects/esp-idf/en/latest/esp32c6/api-reference/peripherals/sdio_slave.html).
This failure precedes CMD53 payload DMA and Wi-Fi authentication.
[IDF slave startup](https://github.com/espressif/esp-idf/blob/v5.5.6/components/esp_driver_sdio/src/sdio_slave.c#L424-L440)
sets IO ready after starting the send and receive paths. This supports a
readiness race as a hypothesis. The installed ESP-AT build and electrical
timing are unknown.

[Espressif #108](https://github.com/espressif/esp-hosted-mcu/issues/108#issuecomment-3550935334)
reports first-access timeouts even after a successful probe and discusses
delaying the first write and probing again. It uses Hosted, not Meck ESP-AT.
[Hosted #167](https://github.com/espressif/esp-hosted-mcu/issues/167) involves
runtime transfers. [ESPHome #26](https://github.com/esphome/esp-hosted-firmware/issues/26)
has the same symptom with a different reported boot problem. The
[provisioning PR](https://github.com/espressif/idf-extra-components/pull/584)
does not establish an ESP-AT fix. [Search scope](search.json) is selective.

## P4 changes

- [Readiness and retry policy](../../guest/probe214.hpp). If both flags
  are clear, sample IOR at 25 ms intervals for up to 500 ms of requested
  waits before writing IOE. Refresh IOE and preserve other function bits.
  If readiness requires IOE, continue the regular enable and bounded poll.
- On enumeration or control failure, wait 100 ms and repeat enumeration
  at 20 MHz on four lines once. Reject an unexpected IDF clock or width.
  Reuse the slot 1 cleanup path before microSD mount. No further EN pulse.
- After two control failures or a failed AT data check, use the existing
  400 kHz single-line fallback. A banner alone never authorizes success.
  No runtime reclocking or additional Wi-Fi join during probing.
- IDF enumeration includes the standard SDIO protocol reset. No C6 firmware
  or persistent configuration is programmed. Existing power-on behavior stays.

## Verification

From firmware/p4-recovery, use the prepared [R2.13](../R2.13-live/README.md)
Windows Ninja trees and fresh output directories on E. The code is an
incremental relink, not a byte-reproducible clean SDK build.

    python guest/build_at212.py <source> <meck-build> <out> --r214
    python tests/run213.py <out> <source>

For any rebuild, check the guest length and embedded SHA-256 against
main/storage.hpp before linking the Recovery. The checks below target the
published files. The flash mock uses the live catalog on a simulated layout.

    python guest/relink_recovery214.py brlive3 <recovery-out>
    python tests/check_at214.py
    ./tests/host.ps1 -LiveCatalog -Meck artifacts/R2.14-live/MECK092.bin -Custom artifacts/R2.13-live/MECK092.bin -Recovery artifacts/R2.14-live/p4-recovery.bin

Board acceptance requires actual_khz=20000, width=4 and AT verified on
attempt 1 or 2, then DHCP and TCP traffic. Attempt 2 means recovery at
20 MHz, not a clean first start. Attempt 3 means degraded mode. Compare
cold and warm boots, 0x107 counts, DMA, microSD, LoRa and Recovery return.
No board result is claimed for R2.14.
