# R2.13 TFT | Recovery and Meck-P4 0.9.2 Wi-Fi

19 December 2026. **Host tests passed. No physical R2.13 run yet.**
For the existing R2 live layout on the LILYGO T-Display P4 TFT only.
Two applications, no bootloader, partition table, NVS image or C6 firmware.

| Application | Existing slot | Bytes | Spare bytes |
|---|---|---:|---:|
| [Recovery](p4-recovery.bin) | factory 0x20000 | 875792 | 41712 |
| [Meck](MECK092.bin) | meshtastic 0x780000 | 7836624 | 420912 |

[SHA-256](SHA256SUMS) and [host checks](host-results.txt).
The R2.13 Recovery catalog accepts R2.8 through R2.13 guests. The previous
Recovery does not authorize this new image. Meck keeps its 0.9.2-tft-at
descriptor. Use the hash to identify it.

## Changes and limits

- WiFi Companion now advances the station, query, association, address,
  TCP server, prompt and send confirmation stages from meck_task. It checks
  the associated SSID before joining. Requests to stop are serialized with
  in-flight commands. The web reader waits for the AT link to be released.
  The actual web fetch and individual driver operations can still block.
- No second task competes for SDIO. A lack of TX credit defers the operation.
  A failed or ambiguous payload is never automatically replayed. A failed
  connection can discard queued frames. Up to three recovery attempts are
  allowed, except for an uncertain binary transfer that requires intervention.
  SEND OK is a module acknowledgement, not an end-to-end receipt.
- RX and TX keep 16 slots each, now circular. One active TCP client.
  Multiple frames per +IPD and split headers are supported. Backlogs beyond
  the queue capacity can still drop messages. No throughput guarantee.
- The P4 vector receive path reserves space for the rounded CMD53 transfer
  and restores the exact length. A 10 ms settle after IOE precedes IOR.
  The 20 MHz probe retains the 400 kHz fallback. Whether this eliminates
  0x107 needs physical measurement. Runtime recovery does not pulse C6 EN.
- Every minute the device reports peak loop interval, peak WiFi service
  time, largest internal DMA block and minimum remaining task stack.
  The compiler emitted warnings including upstream initializer and class
  memory handling warnings. The build was not warning-free.

## Reproduction

Use the prepared Windows R2.12 Ninja trees and ESP-IDF 5.5.6 environment
described in [R2.12](../R2.12-live/README.md), with Meck source base
eb3baaa16c94a4403279fa5b52551761a45dd6c2 and the existing TFT patches.
From firmware/p4-recovery, use fresh output directories. This is an
incremental relink; clean-room bit reproducibility is not established.

    python guest/build_at212.py <source> <meck-build> <out> --r213
    python tests/run213.py <out> <source>

Verify the guest length and embedded digest against main/storage.hpp
before relinking Recovery. A rebuilt image can have a different digest.

    python guest/relink_recovery213.py brlive3 <recovery-out>
    python tests/check_at213.py
    ./tests/host.ps1 -LiveCatalog -Meck artifacts/R2.13-live/MECK092.bin -Custom artifacts/R2.12-live/MECK092.bin -Recovery artifacts/R2.13-live/p4-recovery.bin

The last two commands check the published pair. The storage harness uses
a simulated flash layout with the live catalog. It tests interrupted writes
and restoration, not the physical boot path. The parser and state machine
tests use the generated C++ with fake SDIO and clock. The older stream
prototype in [the audit](../../AUDIT_WIFI_STREAM.md) is not this build.

After approval, verify boot, association and IP, TCP client sync, lost
network and reconnection, LoRa traffic during association, SD mount, gauge,
DMA margin and return to Recovery on the board.
