# P4 Recovery TFT

Recovery permanent pour le LILYGO T-Display P4 TFT HI8561, avec une seule
application invitée et sélection depuis microSD. Le Recovery reste dans la
partition `factory`; les images invitées sont vérifiées puis remplacées dans
la partition `meshtastic` (OTA_1). Le coprocesseur ESP32-C6 n'est pas modifié.

## État au 18 décembre 2026

- **R2.6-live** correspond à la table lue en lecture seule sur le P4 : ESP32-P4
  rev. 1.0, flash 16 MiB. L'application Recovery fait 874 848 octets et tient
  dans `factory` (`0x20000`, `0xe0000`).
- **R2.6-live a été écrit et vérifié sur le P4** à `0x20000`; esptool a confirmé
  le digest. La carte a redémarré. Aucun accès d'écriture au C6 n'a eu lieu.
- **R2.7** ajoute la campagne ESP-EMU avec une microSD FAT32 virtuelle et neuf
  points de coupure pendant les sauvegardes et remplacements. Elle ne modifie
  pas l'image R2.6 installée.
- La campagne R2.7 originale utilise deux images Meck TFT. Une campagne
  complémentaire vérifie la démo JARVIX, plus petite, et la reprise de
  sauvegarde; voir `emu/R2.7-JARVIX.md` et `emu/results/R2.7-JARVIX/`.

Le binaire et les sommes SHA-256 sont dans `artifacts/R2.6-live/`. La table
exacte est documentée dans `emu/R2.6-live.md`; les images `live26*.virtual`
sont des simulations de 16 MiB, pas des dumps du P4.

L'index des fonctions, responsabilités par fichier, firmwares invités et
sources amont est dans [`docs/recovery/SOURCES_AND_FUNCTIONS.md`](../../docs/recovery/SOURCES_AND_FUNCTIONS.md).

## Fonctions

- Menu de Recovery permanent et console série de diagnostic.
- Navigation des BIN sur microSD FAT32, sans formatage automatique.
- Validation d'en-tête ESP32-P4, révision, longueur, hash apposé et empreinte
  autorisée par le catalogue de `main/storage.hpp`.
- Sauvegarde vérifiée de l'application active avant le remplacement.
- Journal transactionnel permettant de détecter et reprendre une sauvegarde
  SD interrompue; restauration contrôlée depuis la carte.
- Écriture OTA suivie d'une relecture et d'une vérification SHA-256 complète.
- Ticket de lancement à usage unique consommé avant transfert à l'invité;
  après redémarrage, le bootloader revient au Recovery.
- Tests de la table physique, du démarrage, du watchdog et des coupures avec
  ESP-EMU; les limites des tests sont précisées dans les rapports.

## Image microSD

`releases/R2.7-sd/` contient une carte préorganisée :

- `MECK092.bin` : Meck-P4 v0.9.2 TFT/SX1262, compilation locale Wi-Fi ESP-AT,
  watchdog et NVS dédiée; ce n'est pas le binaire officiel upstream.
- `JARVIX.bin` : démo TFT de démarrage, pas l'agent SNN/LLM complet.

Copier le contenu de `releases/R2.7-sd/microSD/` à la racine d'une carte FAT32
sans l'effacer. Dans le menu, sélectionner un BIN, maintenir l'action
d'installation, attendre la vérification, puis lancer l'invité. Ce sont des
BIN applicatifs : ne pas les flasher à `0x0`.

## Construire

Environnement de référence : ESP-IDF 5.5.6 local, LVGL 9.4.0 et pilotes
LILYGO présents dans le dossier voisin `T-Display-P4`.

```powershell
python dependencies.py
idf.py -D IDF_TARGET=esp32p4 build
python tests/verify.py build
python releases/R2.7-sd/verify_bundle.py
```

La compilation dépend de correctifs locaux IDF; voir le rapport pour les
limites de reproductibilité. Pour les tests ESP-EMU, suivre `emu/README.md`,
`emu/R2.6-live.md` et `emu/R2.7-live-sd.md`.

## Sources et licences

- Interface de lancement issue du
  [fork DualMesh de pelgraine](https://github.com/pelgraine/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4).
- Base Meck-P4 v0.9.2, commit
  [`eb3baaa`](https://github.com/pelgraine/Meck-P4/tree/eb3baaa16c94a4403279fa5b52551761a45dd6c2).
- Pilotes TFT et matériel :
  [LILYGO T-Display-P4](https://github.com/Xinyuan-LilyGO/T-Display-P4).
- Bootloader/OTA :
  [ESP-IDF P4 bootloader](https://docs.espressif.com/projects/esp-idf/en/v5.5.4/esp32p4/api-guides/bootloader.html)
  et [OTA API](https://docs.espressif.com/projects/esp-idf/en/v5.5.4/esp32p4/api-reference/system/ota.html).
- Émulateur : [ESP-EMU](https://github.com/espressif/esp-emu).

Le code est GPL-3.0; conserver les notices tierces présentes dans le dossier.
Le contrôle SHA autorise des images connues mais ne confine pas le code invité.
Un firmware invité peut écrire dans les ressources accessibles au P4; n'ajouter
aucune image au catalogue sans l'auditer.
