# R2.9-live • LILYGO T-Display P4 TFT HI8561

**Hardware tested on 18 December 2026. Recovery returned on all three runs.
Meck crashes during UI creation and the SDIO link times out.**
See the [hardware report and serial evidence](hardware/README.md).
The original build notes follow.
Only two application images are included. Keep the existing R2 bootloader,
partition table and C6 firmware. Never concatenate these files.
R2.8 Recovery does not recognize this new Meck digest. R2.9 accepts both
R2.8 and R2.9 Meck for backup and restoration.

| App | Existing partition | Limit |
| --- | --- | ---: |
| p4-recovery.bin | factory at 0x20000 | 917,504 B |
| MECK092.bin | meshtastic at 0x780000 | 8,257,536 B |

[LVGL preview](../../sim/recovery-r29.png) uses simulated storage.

## Incident on R2.8, physical P4

The 0.9.2-tft-at guest started ESP-Hosted before app_main. The ESP-AT
driver then saw six CMD53 timeouts (0x107). The SDHC card mounted.
Meck initialized mesh_nvs successfully. The SX1262 read path reported
80 failed private SPI RX buffer allocations. The crash was an explicit
abort at 0x4ff03841 (lock_init_generic, newlib locks.c:77) after
xQueueCreateMutex failed. The decoded stack contains __sfp, _fopen_r,
voice_inbox_load (MeckUI.cpp:13500) and meck_ui_build_screens.
The observed abort does not establish a damaged inbox or a faulty C6.
The bootloader returned to factory. The separate manual reset test also
returned to Recovery. No private device logs or data are included.

[Meck issue 21](https://github.com/pelgraine/Meck-P4/issues/21)
describes the older 0.8.1 watchdog failure. The later 0.9.2 failure
was captured after UI startup had begun.

## Changes and checks

- The AT build drops the forced whole-archive link of esp_hosted.
  The ELF check rejects Hosted auto-init. No C6 image is packaged.
- The P4 reads CCCR function readiness with a bounded wait before CMD53.
  The high byte of the function 2 block size goes to 0x211.
- The 32 KiB LVGL task stack is allocated in PSRAM on this XIP build.
  Driver buffers retain their original capabilities. The net internal
  RAM benefit and the Wi-Fi outcome require a live measurement.
- R2.9 prints internal heap, DMA free/largest/minimum and PSRAM before
  SDIO, radio, MeshCore, UI and home. Verify no SPI RX errors, working
  SX1262 reception, clean ESP-AT startup, home screen and reset return.
  Test Wi-Fi separately if the saved Wi-Fi companion preference is off.
- Remaining audit item: Hardware_Sdio::begin uses OR between frequency
  exclusions, so explicit frequencies fall back to default. This build
  uses the default. No frequency change was attempted.

## Reproduction

Use a prepared ESP-IDF Ninja build of Meck eb3baaa TFT ESP-AT with the
same project patches and toolchain as R2.8. This is an incremental relink,
not a clean SDK distribution. The output folder must be new.

```
python guest/build_at29.py E:/P4-1217/m092 E:/P4-1217/bm092 E:/P4-1217/R2-tests/at29
python tests/check_at29.py
```

The check tests the archived pair. Rebuilding can change the embedded
digest. Update the live catalog in main/storage.hpp before compiling
Recovery with P4_LIVE_TABLE=ON and P4_LIVE_TEST=OFF. Run tests/verify_live.py
on the Recovery build directory. Never install a test catalog on hardware.
