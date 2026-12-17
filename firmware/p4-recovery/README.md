# P4 Recovery TFT · R1

Prototype de développement pour LILYGO T-Display P4 TFT HI8561 sans clavier, P4 rev. 1.0, flash de 16 Mio. Aucun essai physique. **Ne pas flasher.** Le plan de migration, la sauvegarde des données et la restauration ROM USB ne sont pas validés. Voir [l'audit](../../docs/recovery/RAPPORT_RECOVERY_TFT_2026-12-17.md).

Ce dérivé GPL-3.0 du [fork DualMesh de pelgraine](https://github.com/pelgraine/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/tree/7424d8b749ee900e8f9c840ef61efeb843b9c1cc) remplace les deux choix de démarrage par une application active unique. Modifications du 17 décembre 2026.

- Factory de 1,5 Mio à 0x20000, application de 13,5 Mio à 0x1A0000, fin exclusive 0xF20000. Les réservations mesh_nvs et mesh_fs restent provisoires. Ne pas remplacer la table d'une carte existante avec ce CSV.
- Menu permanent sans compte à rebours. La tâche console UART est créée avant les pilotes TFT. Commandes list et boot. Le port USB de secours reste à qualifier.
- La carte FAT32 est montée sur demande, sans formatage. Placer les BIN applicatifs directement dans /P4/firmware. Sélection puis appui long pour installer. Une sauvegarde save-<empreinte>.bin est sélectionnable comme une application. Seul le binaire est copié. Les données NVS, contacts, paramètres et fichiers ne sont pas sauvegardés.
- Seuls les deux BIN locaux décrits dans l'audit sont autorisés par taille et SHA-256 du contenu ESP-IDF avant le suffixe de 32 octets. Les empreintes de fichier complet sont différentes. Aucune signature de catalogue externe. Une recompilation d'un invité change normalement son empreinte.
- Aucune mise à jour ni initialisation de protocole C6 dans le Recovery. Les appels directs au reset global XL9535 ont été retirés. Vérifier les rails partagés et EN sur carte avant de conclure à l'indépendance électrique. Les firmwares invités ont leurs propres pilotes.
- Le bootloader est celui d'ESP-IDF avec rollback. Un invité qui confirme l'OTA peut rester sélectionné après reset. Le retour inconditionnel à factory nécessitera R2. Un seul emplacement ne fournit aucun rollback A/B.

## Construire sans carte

Environnement utilisé sur E: sous Windows, ESP-IDF 5.5.6 local a45de8ccca14543ede6e6342f1e16931a9c601ac modifié, LVGL 9.4.0, RadioLib 7.8.1. La reproductibilité bit à bit du SDK local reste à établir. Utiliser un environnement ESP-IDF activé. Les pilotes sont récupérés dans un dossier voisin T-Display-P4. Le script ne met pas à jour les clones existants.

```powershell
python dependencies.py
idf.py -D IDF_TARGET=esp32p4 build
python tests/verify.py build
```

## Essais hôte

Utiliser Python, PowerShell, clang et clang++ avec IDF_PATH défini. Le banc simule la flash, les primitives ESP-IDF et la sélection de démarrage. Il exécute la logique de stockage de main/storage.hpp. Aucun écran, bus SD, redémarrage réel, panne électrique ou code invité n'est simulé matériellement.

```powershell
python tests/fixtures.py E:/tmp/r1-fixtures
E:/tmp/r1-fixtures/tests/host.ps1 E:/tmp/r1-fixtures/a.mock E:/tmp/r1-fixtures/b.mock E:/tmp/r1-fixtures/wrong.mock
```

Les fichiers synthétiques non amorçables emploient une copie isolée du catalogue. Pour les deux applications locales de référence, utiliser tests/host.ps1 avec les chemins des BIN Meck, JARVIX puis Recovery. Le troisième doit être refusé. Les binaires invités ne sont pas redistribués.

## Résultats R1 · 0.1.0-tft

Compilation terminée. Application 831872 octets, SHA-256 complet 15407241d2b57e474e05e1f0edd5ca4b172ce127c8d165c3d9784c409d209ba1. Bootloader 23152 octets, marge 1424 octets. Vérification hors ligne des images et de la table réussie. Deux campagnes de 100 alternances sur hôte, l'une avec des fichiers synthétiques, l'autre avec les deux BIN locaux. Le banc vérifie aussi les interruptions, la restauration, les limites d'écriture et le refus de fichiers altérés.

**Limite R1**. Le chemin de remplacement traite une image invalide comme un emplacement vide. Une sauvegarde peut aussi être masquée au-delà de 64 entrées. Cette révision sert de référence de développement uniquement.
