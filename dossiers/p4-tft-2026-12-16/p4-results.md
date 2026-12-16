# Muse on LilyGO T-Display P4 TFT – 2026-12-16

784 public forks inventoried. 361 with a push timestamp after creation. 718/722 raw build manifests and scripts retrieved from 359 default branches. 360/361 branch listings, 5170 refs, 10 P4-named branch trees. 22 P4 hits in upstream issues and PRs. No exact HI8561 target located within that scope. One inaccessible repository, no hardware test of these forks.

- [BoardP4C6_VN](https://github.com/HarryNN0814/muse-gadget-sdk/blob/1e448e1b183d9f2cc4c5896a4c6778554bb06b93/esp32/devices/sdkconfig.muse-p4r-lcd43) — P4 rev 1.x, 16 MB flash, 32 MB PSRAM. C6 reset GPIO54, SDIO 1. Requires Hosted.
- [Board-specific notes](https://github.com/HarryNN0814/muse-gadget-sdk/blob/1e448e1b183d9f2cc4c5896a4c6778554bb06b93/esp32/devices/boardp4c6-vn.md) — ST7102 and ES8388 differ. Reports first-frame stall with esp_lv_adapter under 6.0.1. Uses esp_lvgl_port.
- [Waveshare 4B](https://github.com/waelsamy/muse-gadget-sdk/blob/71560bac887bfdbf1c063daebd99d72560bc2a58/esp32/components/muse/boards/board_waveshare_p4_4b.c) — MIPI and ES8311 speaker, ES7210 input. Hosted.
- [Waveshare 3.5](https://github.com/menemy/muse-gadget-sdk/blob/c1e91b3f8ff7df602813cb32ad32d199007e27d1/esp32/devices/waveshare-p4-lcd35.md) — ES8311 input and output, SPI panel. See merged PR 191.
- [KSDIY](https://github.com/Kevincoooool/muse-gadget-sdk/blob/9049d477aecf61b6207a2cb480a7700f4d5723ef/esp32/devices/ksdiy-p4xc5.md) — MIPI, C5, open PR 52.
- [Linux p4 loop](https://github.com/irol765/muse-gadget-sdk/blob/81308fc09b372f602346a9ab7aaa3d5c2907b4d7/linux/src/musegadget/p4_loop.py) — WK-155. Unrelated to ESP32-P4.
- [Meck](https://github.com/pelgraine/Meck-P4/blob/6034ffa69de65f69433ae380f08d7cd0ae122f02/README.md) — Wi-Fi builds use ESP-AT. Replacing the C6 firmware changes both slots.

## Search record

https://api.github.com/search/commits?per_page=100&q=%22muse-gadget-sdk%22%20%22P4%22

https://api.github.com/search/commits?per_page=100&q=%22Muse%22%20%22T-Display-P4%22

https://api.github.com/search/issues?per_page=100&q=repo%3Afacebookincubator/muse-gadget-sdk%20P4

https://api.github.com/search/issues?per_page=100&q=repo%3Afacebookincubator/muse-gadget-sdk%20HI8561

https://api.github.com/search/repositories?per_page=100&q=muse-gadget-sdk%20P4%20fork%3Atrue

Web queries — site:github.com "muse-gadget-sdk" "T-Display-P4" fork LilyGo HI8561 and site:github.com "muse-gadget-sdk" "P4" esp32 p4 boards pull requests waveshare lilygo

Evidence in the local investigation folder in scan.jsonl, branches.jsonl, *.tree.json, 52files.json, 191files.json and the retrieved SDK files.
