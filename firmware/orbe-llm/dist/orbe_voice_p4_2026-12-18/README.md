# ORBE vocal P4 — firmware prêt à flasher (18 décembre 2026)

Build `emu_tts_i2s` : Transformer Q8 + Engram P4 + minGRU 224 + PicoTTS fr-FR + sortie I2S/ES8311.
Cible : LILYGO T-Display P4 TFT HI8561, ESP32-P4 révision 1.0, flash 16 Mio.

## Fichiers

| Fichier | Offset de flash | Taille | SHA-256 |
|---|---:|---:|---|
| `bootloader.bin` | `0x2000` | 23 056 o | `f0f1941f00316da6b133e0da54ad12c06b750920772aff220764a1ad2e0dc8e2` |
| `partition-table.bin` | `0x8000` | 3 072 o | `86dd197d0352d02e343b69444ea0dea809f82ea6d493a56973061fec60c6f62b` |
| `lang_p4.bin` | `0x10000` | 2 853 568 o | `f698fc8cfeca52c4914bd7c029b603365f10709f1abb9883616bac98274bf51e` |
| `orbe_voice_merged.bin` | `0x0` | 2 919 104 o | voir `SHA256SUMS` |

`orbe_voice_merged.bin` contient les trois fichiers aux mêmes offsets (flash à `0x0`).

## Flash (Windows)

Double-clique ou lance dans un terminal ESP-IDF :

```bat
flash.cmd COM4
```

Le script vérifie la puce (`chip_id`), sauvegarde toute la flash 16 Mo dans `backup_COMx.bin` si elle n'existe pas encore, puis écrit bootloader, table de partitions et application. Ensuite :

```sh
idf.py -p COM4 monitor
```

Ou en manuel :

```sh
python -m esptool --chip esp32p4 -p COM4 -b 460800 write_flash --flash_mode dout --flash_freq 80m --flash_size 16MB 0x2000 bootloader.bin 0x8000 partition-table.bin 0x10000 lang_p4.bin
```

## Avertissement

Ce firmware utilise sa propre table de partitions (application à `0x10000`). Il remplace le bootloader, la table et l'application existants (donc Recovery à `0x20000` et Meck à `0x780000` sur le layout R2.9). Restaure `backup_COMx.bin` pour revenir à l'état précédent.

## Installation via Recovery P4

Pour garder le Recovery, installer `lang_p4.bin` comme firmware invité via le Recovery (catalogue `storage.hpp`) : la taille et le digest sont déjà référencés pour cette image. Ne pas flasher `orbe_voice_merged.bin` à `0x0` sur une carte avec Recovery.

Commande de build compatible Recovery (table live) :

```sh
idf.py -B build/orbe_recovery -D SDKCONFIG=build/orbe_recovery/sdkconfig \
  -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" \
  -D PARTITION_TABLE_CSV_PATH=partitions-recovery.csv \
  -D ORBE_AGENT_TOOLS=1 -D ORBE_TTS=1 -D ORBE_TTS_I2S=1 \
  -D ORBE_MINGRU=1 -D ORBE_ENGRAM=1 build
```

Le chemin audio ES8311/XL9535 et la console UART (`<texte>`, `/reset`, `/sample`, `/mingru`, `/tools`, `/help`) sont testés dans ESP-EMU avec carte co-simulée seulement ; le premier essai sur carte reste à faire.
