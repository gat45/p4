# R2.10-live | T-Display P4 TFT HI8561

Built on E: and tested offline. **Hardware validation pending.**
[Previous hardware failures](../R2.9-live/hardware/README.md) | [LVGL simulation](../../sim/recovery-r210.png) | [Full-file hashes](SHA256SUMS)

| Application only | Existing slot | Bytes | Remaining |
|---|---|---:|---:|
| p4-recovery.bin | factory 0x20000 | 875568 | 41936 |
| MECK092.bin | meshtastic 0x780000 | 7840096 | 417440 |

No bootloader, partition table, NVS or C6 image is included. Do not merge these
files or use the standard R2.7 SD package on this layout. R2.10 recognizes
the R2.8 and R2.9 Meck digests as well as the new one.

## Changes and checks

Meck 0.9.2 TFT ESP-AT now requests 10 MHz. The P4 driver previously rejected
explicit clock values because it combined inequalities with OR. Enable SDIO
function 1 with read-modify-write, poll readiness up to 100 times with 10 ms
delays and stop after eight failed status reads. Log the actual clock.
This does not guarantee that subsequent CMD53 transfers succeed.

Link LVGL core allocation, reallocation and free to the capability heap.
Request 8-bit PSRAM for LVGL allocations, keeping internal memory available
for SPI DMA and locks. No internal fallback on PSRAM exhaustion. Log free,
minimum and largest internal DMA block through after-home. The Recovery
uses an aligned TFT buffer, reports progress and checks the new guest hash.

From firmware/p4-recovery with the prepared R2.9 Meck TFT AT source tree
and configured Ninja build, use a fresh output directory for the guest.

```
python guest/build_at210.py <meck-source> <meck-build> <out>
python tests/at210_host.py <out>
python tests/check_at210.py
python tests/verify_live.py <live-recovery-build>
```

The host test mocks SDIO and heap calls. The binary checks cover descriptors,
appended SHA-256, slot limits and catalog entries. The simulator uses mock
storage. On hardware check F1 ready, CMD53, Wi-Fi association, SX1262 RX,
DMA failures, after-home memory and return to Recovery after reset.
