# Official Meck-P4 v0.8.1 TFT no-keyboard resets during startup under DualMesh (HP_SYS_HP_WDT_RESET)

## Summary

On a LilyGO T-Display P4 with the HI8561 TFT, the official v0.8.1 no-keyboard application resets about 1.2 seconds after printing its version. I observed seven watchdog resets across two test runs. The official v0.7.1 TFT build reaches the home screen on the same board. Neither application contains Orbe modifications.

## Hardware and software

- ESP32-P4 revision 1.0, 16 MiB flash, 32 MiB PSRAM, HI8561 TFT, SX1262, no physical keyboard detected.
- The C6 responds to ESP-AT in v0.7.1. No C6 firmware changes were made.
- Both apps report ESP-IDF v5.4.1.
- [Official v0.8.1 release](https://github.com/pelgraine/Meck-P4/releases/tag/v0.8.1), file meck-p4-0.8.1-tft.nokeyboard-merged.bin, SHA-256 cf3a9e065b8c0d7b8c9bb6bbe41e80354acb8d18f1bf7197ba4c18447c8a35ba.
- App extracted from offset 0x10000, 7,966,128 bytes, SHA-256 b33bc03363ba2ca44cdbd1ff74e940fd59b70b2fd9ee0ec75312eb0df1c36dd3. The image checksum and appended SHA-256 passed.
- [Official DualMesh bundle](https://github.com/pelgraine/Meck-P4/releases/tag/dualmesh-v1), v0.7.1-meck-tft.bin, SHA-256 874bb0ba274c6bd3e392014e05ffafceb929e92993d6d928f2c9f08e0fe6aa64.

## Reproduction on a test board

1. Use [DualMesh v0.2.0](https://github.com/Mikhail-Za/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/releases/tag/v0.2.0) with its standard partition table. Back up the device before changing firmware.
2. Install the extracted v0.8.1 application in slot 0 at 0x100000. A merged image cannot be used as a slot payload.
3. Monitor UART at 115200 baud and select slot 0. Expect the Meck home screen. Observe a watchdog reset followed by an automatic retry. Tap the launcher splash to interrupt retries.
4. For comparison, the official DualMesh bundle with v0.7.1 in slot 0 loads the home screen and initializes the C6 and SX1262.

## Observations

| Launcher | App and layout | Outcome |
|---|---|---|
| Mikhail-Za v0.2.0 | 0.8.1, stock slot 0 | Six watchdog resets in the captured run |
| Pelgraine dualmesh-v1 | 0.7.1, stock slot 0 | Home screen loaded |
| Pelgraine dualmesh-v1 | 0.8.1, enlarged slot 1 at 0x780000 | One watchdog reset, then I selected slot 0 |
| Pelgraine dualmesh-v1 | 0.7.1, same custom table, slot 0 at 0x100000 | Home screen loaded again |

The slot 1 test used a custom table. The standard slot 1 is too small. Both applications and the modified table were verified against flash. The two runs changed both the launcher and the slot, so they cannot isolate a single variable.

Selected UART lines from the slot 1 run, with host timestamps in seconds.

~~~text
6.91 I (2235) esp_psram: SPI SRAM memory test OK
7.03 I (2249) app_init: App version:      v0.8-1-gf514930
7.13 I (2354) main_task: Calling app_main()
7.14 Meck: DFS enabled (max=360 MHz, min=40 MHz, light_sleep=0)
7.15 W (2374) usb_phy: Using UTMI PHY instead of requested internal PHY
7.18 W (2404) tusb_desc: No String descriptors provided, using default.
8.25 rst:0x7 (HP_SYS_HP_WDT_RESET),boot:0x30f (SPI_FAST_FLASH_BOOT)
8.26 Core0 Saved PC:0x4ff00000
8.26 Core1 Saved PC:0x4ff01160
8.31 W (51) boot.esp32p4: CPU has been reset by WDT.
~~~

## What would help diagnose this

The first 113 lines starting at app_main match in [0.7.1](https://github.com/pelgraine/Meck-P4/blob/0.7.1/main/examples/lvgl_9_ui/main.cpp#L5693-L5805) and [v0.8.1](https://github.com/pelgraine/Meck-P4/blob/v0.8.1/main/examples/lvgl_9_ui/main.cpp#L5745-L5857). This is a source comparison. The build flags and linked code can differ. The v0.8.1 log reports 19,008 KiB in the main PSRAM heap region versus 32,768 KiB in v0.7.1. This difference alone does not establish a memory fault.

The USB warnings also occur on the working build. The filtered log has no panic backtrace. I have not tested a standalone v0.8.1 installation. Could you share the matching v0.8.1 no-keyboard sdkconfig and ELF/map, and confirm whether this build has been tested with DualMesh? The app descriptor ELF SHA-256 is 31da15fcb726762acdb32f34a430c069d6a135752f637a46b0f30c0a081cabf8.

A useful next test would compare standalone and DualMesh boots with the same application, with timing markers around USB CDC, XL9535 initialization, power sequencing and SGM38121 startup.
