# ESP-EMU 1.6.0 · validation R1.2 sur WSL2

Deux tests hors carte du 17 décembre 2026. Aucune connexion au P4 ou au C6 physique. Aucun invité installé dans la flash virtuelle.

| Test | Résultat observé |
|---|---|
| BIN factory R1.2 inchangé | ROM rev. 1.0, flash 16 Mio, PSRAM 32 Mio, test mémoire réussi et factory chargée à 0x20000. Lecture de l'identité HI8561 à zéro. Le firmware bascule sur la console. Les commandes list et boot détectent le slot vide et refusent le démarrage. |
| Copie expérimentale avec identité de dalle simulée | Initialisation HI8561, tactile et rétroéclairage déclarée réussie. Capture de la sortie DSI en 540 × 1168 avec le menu et le bouton de démarrage désactivé. |

![Flux DSI du test avec identité de dalle simulée](dsi.png)

Le modèle I2C est un fichier de registres pour XL9535 (0x20), SGM38121 (0x28) et tactile (0x68). Il ne reproduit ni la puissance des rails ni les gestes physiques. Le second test fournit uniquement l'identité 0x8561 dans une copie temporaire du pilote pour franchir la lecture DSI non implémentée. Le contrôle original reste présent dans le BIN publié. Le test de clics et d'installation sur carte virtuelle est distinct et s'exécute [avec SDL](../sim/README.md).

## Reproduire sur E: dans un dossier vide

1. Installer le [binaire Linux x86_64 officiel](https://github.com/espressif/esp-emulator/releases/tag/v1.6.0) sous WSL2, décompresser esp-emu à la racine du dossier. SHA-256 vérifié de l'archive téléchargée, 702c6b3e10eeca2634c4a760cb7f03997a47cbf30c58fc155c95f7b610402dec.
2. Extraire [les outils de la même version](https://github.com/espressif/esp-emulator/tree/v1.6.0/tools) dans esp-emulator-1.6.0/tools et copier make-efuse.py à la racine du dossier. Copier esp32p4_rev0_rom.elf depuis esp-rom-elfs fourni avec ESP-IDF. La ROM par défaut vise une autre révision. Voir le [guide des révisions de puce](https://github.com/espressif/esp-emulator/blob/v1.6.0/docs/guides/CLI.md).
3. Dans PowerShell avec ESP-IDF activé, depuis firmware/p4-recovery, exécuter les scripts ci-dessous sur un build Windows Ninja de confiance. Remplacer les chemins par ceux de votre espace de travail. La seconde commande est facultative et dépend de la règle de lien Ninja générée dans cette version d'ESP-IDF. Elle crée uniquement une image virtuelle de test.
4. Sous WSL2, depuis le dossier contenant l'émulateur et les fichiers .virtual, exécuter bash smoke.sh pour la console ou bash smoke.sh --panel pour les deux essais. Le script crée son propre fichier eFuse simulé et des journaux locaux. La visualisation DSI utilise le port TCP local 5595. Ne jamais utiliser un dump réel pour ce test.

```powershell
python emu/assemble.py E:/build E:/emu-P4/r12.virtual
python emu/panel_mock.py E:/build E:/emu-P4/panel.virtual
Copy-Item emu/smoke.sh E:/emu-P4/
```

SHA-256 de la flash virtuelle de référence, cb4ad4ecd19e012fa63707215d6837e98801c442193919dd4346b6c7ca41e54e. Les images virtuelles et la ROM ne sont pas distribuées. Aucun de ces essais ne valide la récupération après coupure réelle, la protection des NVS ou le retour au menu après confirmation OTA.

## R2.6-live — table réellement présente sur le P4

La variante [R2.6-live](R2.6-live.md) utilise la table lue en lecture seule sur le P4 TFT. Elle est simulée avec ESP-EMU 1.6.0 sous WSL2. Les scripts `live_layout_check.py`, `live_migration_check.py` et `live_boot_check.py` vérifient respectivement les limites de 16 MiB, la migration NVS et le transfert Recovery vers le slot `meshtastic` OTA_1.

Les artefacts reproductibles sont dans `../artifacts/R2.6-live/`. Aucun flash physique et aucune commande C6 ne sont nécessaires. Le retour au Recovery après gel est documenté dans [R2.6-live-watchdog.md](R2.6-live-watchdog.md) et vérifié par `live_watchdog_check.py` avec un invité watchdog synthétique isolé du catalogue de production.

La campagne complémentaire [R2.7-JARVIX](R2.7-JARVIX.md) vérifie le remplacement d'un Meck TFT par le JARVIX de démonstration et la restauration Meck aux neuf points de coupure. Elle utilise des images et une carte entièrement virtuelles; le détail et les sorties sont dans `results/R2.7-JARVIX/`.
