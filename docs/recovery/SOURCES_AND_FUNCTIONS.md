# Recovery P4 — fonctions, sources et provenance

État : 18 décembre 2026. Ce document indexe les sources regroupées dans le
présent dépôt et les dépendances externes utilisées par le Recovery TFT.

## Architecture d'exécution

```text
ESP32-P4 ROM → bootloader R2 → Recovery `factory`
                                  │
                                  ├─ menu LVGL / console UART
                                  ├─ SD FAT32 → validation → sauvegarde → OTA_1
                                  └─ ticket one-shot → application invitée
                                      reset / watchdog → Recovery `factory`
```

Le Recovery reste local au P4. Il n'initialise pas le C6 et ne change pas son
firmware. La carte et l'image d'application ci-dessous sont celles vérifiées
sur le matériel; les variantes d'émulation sont identifiées séparément.

## Carte des fonctions dans le code

| Source | Responsabilité | Points d'entrée importants |
|---|---|---|
| `firmware/p4-recovery/main/main.cpp` | vérifie le layout réel, démarre la console, l'écran, la SD à la demande et les actions | `app_main`, sélection d'image, lancement manuel |
| `firmware/p4-recovery/main/ui.hpp` | menu TFT, sélection par tactile, action longue d'installation et progression | création du menu / callback tactile |
| `firmware/p4-recovery/main/storage.hpp` | allowlist, validation ESP32-P4, sauvegarde SD, journal, remplacement OTA et reprise | `Active`, `Allowed`, `CompatibleApp`, `Inspect`, `SaveImage`, `Backup`, `Install`, `ResumePartial`, `Boot` |
| `firmware/p4-recovery/main/migration.hpp` | export et migration contrôlée des données NVS Meck | sauvegarde source, contrôle et copie vers `mesh_nvs` |
| `firmware/p4-recovery/bootloader_components/r2/selector.c` | lecture/consommation du ticket one-shot et choix Recovery/invité | sélection dans le chemin de boot ESP-IDF |
| `firmware/p4-recovery/bootloader_components/r2/ticket.h` | format/version/constantes du ticket de démarrage | structure binaire et états commit |
| `firmware/p4-recovery/partitions-live.csv` | table compile-time pour la table de la carte effectivement lue | factory `0x20000`, invité `0x780000` |
| `firmware/p4-recovery/tests/` | contrôles binaires, mocks hôte et vérification de table | `verify.py`, `verify_live.py`, `host.cpp` |
| `firmware/p4-recovery/emu/` | scénarios ESP-EMU, watchdog, SD et coupures | `live_*_check.py`, `live_sd_replace.py` |

Les détails de stockage et les limites sont décrits dans
[`firmware/p4-recovery/README.md`](../../firmware/p4-recovery/README.md),
[`emu/R2.6-live.md`](../../firmware/p4-recovery/emu/R2.6-live.md),
[`emu/R2.7-live-sd.md`](../../firmware/p4-recovery/emu/R2.7-live-sd.md) et
[`emu/R2.7-JARVIX.md`](../../firmware/p4-recovery/emu/R2.7-JARVIX.md).

## Firmware invité et sources

- **MECK092.bin** est une compilation locale Meck-P4 v0.9.2 TFT/SX1262 Wi-Fi.
  Elle utilise ESP-AT sur le C6 et ne nécessite donc pas de changement du C6.
  La source de base est le commit [`eb3baaa`](https://github.com/pelgraine/Meck-P4/tree/eb3baaa16c94a4403279fa5b52551761a45dd6c2).
  Le binaire ajoute les modifications locales indiquées dans le README du
  paquet; il ne faut pas le présenter comme artefact upstream.
- **JARVIX.bin** est une petite démo autorisée par empreinte. Son code source
  exact n'a pas été retrouvé dans l'arbre versionné; le dépôt le marque donc
  comme binaire de test seulement, pas comme implémentation SNN/LLM.
- **Orbe-LLM** et **Orbe-TFT** sont fournis séparément dans
  `firmware/orbe-llm/` et `firmware/orbe-tft/` comme bases de firmware custom.
  Ils ne sont pas la source de JARVIX.bin et ne sont pas acceptés par le
  catalogue Recovery tant que leurs images compilées n'ont pas été ajoutées
  et validées.

## Dépendances et références amont

| Source | Rôle / provenance |
|---|---|
| [DualMesh Boot Launcher for LilyGo T-Display P4](https://github.com/pelgraine/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/tree/7424d8b749ee900e8f9c840ef61efeb843b9c1cc) | base GPL-3.0 du menu de lancement et de l'intégration de carte |
| [Meck-P4 commit `eb3baaa`](https://github.com/pelgraine/Meck-P4/tree/eb3baaa16c94a4403279fa5b52551761a45dd6c2) | version de base du profil guest Meck TFT |
| [LILYGO T-Display-P4](https://github.com/Xinyuan-LILYGO/T-Display-P4) | pilotes écran, bus et périphériques du P4 |
| [ESP-IDF 5.5.4 bootloader](https://docs.espressif.com/projects/esp-idf/en/v5.5.4/esp32p4/api-guides/bootloader.html) | sélection de démarrage et partitions |
| [ESP-IDF 5.5.4 OTA](https://docs.espressif.com/projects/esp-idf/en/v5.5.4/esp32p4/api-reference/system/ota.html) | écriture et vérification applicative |
| [ESP-EMU](https://github.com/espressif/esp-emu) | simulateur employé pour les tests virtuels |

Les commits épinglés des six pilotes utilisés par `dependencies.py` sont
listés directement dans ce script. Les pilotes ne sont pas recopiés dans le
Recovery repo; le script récupère uniquement les révisions exactes et refuse
de modifier un checkout local déjà présent.

## État de validation

- Flash applicatif R2.6-live à `0x20000`, digest vérifié, redémarrage du P4.
- Table ciblée vérifiée en lecture seule sur le P4 TFT rev. 1.0.
- Campagne ESP-EMU R2.7 : neuf points de coupure Meck↔Meck et neuf points
  supplémentaires Meck↔JARVIX, avec sauvegarde byte-exacte et retour vérifié.
- Le tactile HI8561, les coupures électriques et le démarrage physique des
  firmwares invités ne sont pas validés par ces campagnes d'émulation.
- Le C6 n'a pas été reflashé dans cette séquence.
