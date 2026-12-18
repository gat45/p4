# R2.8-live — Meck 0.9.2 TFT Wi-Fi

For partitions-live.csv only. Meck TFT HI8561 / SX1262 / ESP-AT now checks
mesh_nvs at 0xf60000 (64 KiB). The older 0xf20000 guest refuses this layout.
Use the paired Recovery with the updated embedded image digest. The guest
header in this revision targets the live layout only. For the older simulated
layout use the previous guest revision. No NVS migration is performed by this fix.

- MECK092.bin — app only, OTA_1 at 0x780000, 7,965,984 bytes.
- p4-recovery.bin — factory at 0x20000, 875,104 bytes. Identify by SHA256,
  not the inherited project version.
- Bootloader (R2.6), partition table and initial OTA data are simulation
  inputs. Do not write a merged virtual image, partition table or OTA data
  over an existing installation. No C6 firmware included.

Checked the linked NVS wrappers and tests/verify_live.py on host.
From the ESP-EMU directory run python3 /path/to/emu/live_meck_reboot.py
/path/to/artifacts/R2.8-live with an absolute build path. This uses a fresh
virtual flash. WSL2 startup timed out during preparation. Boot, recovery
return and contact retention on hardware remain unverified.
