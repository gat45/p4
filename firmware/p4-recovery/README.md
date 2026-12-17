# P4 Recovery TFT · R2.5 (0.2.5-tft)

**[Table physique incompatible, bouton tactile et chargeur R2.5](emu/R2.5.md)**

[Migration NVS](emu/R2.4.md)(emu/R2.4.md) · [Reprise SD, NVS et tactile R2.3](emu/R2.3.md) · [Meck, watchdog et microSD sous ESP-EMU](emu/R2.2.md) · [Watchdog et coupures R2.1](emu/R2.1.md) · [R2 et tests de redémarrage](emu/R2.md) · [Simulateur Windows et capture R1.2](sim/README.md) · [Archives ESP-EMU R1.2](emu/README.md)

Prototype de développement pour LILYGO T-Display P4 TFT HI8561 sans clavier, P4 rev. 1.0, flash de 16 Mio. Seule la table physique a été lue. Aucun essai du nouveau Recovery sur carte. **Ne pas flasher.** Le plan de migration, la sauvegarde des données et la restauration ROM USB ne sont pas validés. Voir [l'audit](../../docs/recovery/RAPPORT_RECOVERY_TFT_2026-12-17.md).

Ce dérivé GPL-3.0 du [fork DualMesh de pelgraine](https://github.com/pelgraine/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/tree/7424d8b749ee900e8f9c840ef61efeb843b9c1cc) remplace les deux choix de démarrage par une application active unique. Modifications du 17 décembre 2026.

- Factory de 1,5 Mio à 0x20000, application de 13,5 Mio à 0x1A0000, fin exclusive 0xF20000. Les réservations mesh_nvs et mesh_fs restent provisoires. Ne pas remplacer la table d'une carte existante avec ce CSV.
- Menu permanent sans compte à rebours. La tâche console UART est créée avant les pilotes TFT. Commandes list, boot, nvs-backup et nvs-migrate. Le port USB de secours reste à qualifier.
- La carte FAT32 est montée sur demande, sans formatage. Placer les BIN applicatifs directement dans /P4/firmware. Sélection puis appui long pour installer. Une sauvegarde save-<empreinte>.bin est sélectionnable comme une application. Seul le binaire est copié. La sauvegarde du BIN exclut les données. Pour les anciennes NVS Meck, utiliser séparément la migration R2.4 avant le premier démarrage du Meck isolé. Elle sauvegarde la source en flash sans modifier les fichiers SD.
- Les deux BIN historiques et les variantes Meck TFT Wi-Fi avec watchdog R2.1, R2.2 et R2.3 sont autorisés par taille et SHA-256 du contenu ESP-IDF avant le suffixe de 32 octets. Les empreintes de fichier complet sont différentes. Aucune signature de catalogue externe. Une recompilation d'un invité change normalement son empreinte.
- Aucune mise à jour ni initialisation de protocole C6 dans le Recovery. Les appels directs au reset global XL9535 ont été retirés. Vérifier les rails partagés et EN sur carte avant de conclure à l'indépendance électrique. Les firmwares invités ont leurs propres pilotes.
- R2 consomme une autorisation à usage unique avant de transférer le contrôle à l’invité. Après un reset, même si l’OTA a été confirmée, le chargeur revient sur factory. R2.4 utilise le bootloader R2 et requiert la table R2.4 avec son nouveau journal. Aucun rollback A/B.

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

**Limite historique R1, corrigée en R1.1**. Le chemin de remplacement traite une image invalide comme un emplacement vide. Une sauvegarde peut aussi être masquée au-delà de 64 entrées. Cette révision sert de référence de développement uniquement.

## R1.1 · 0.1.1-tft · 17 décembre 2026

**Version expérimentale pour essais hors carte uniquement.** Le BIN de référence dans artifacts/ est l'application factory seule. Ce fichier ne constitue ni une image fusionnée ni un invité à copier sur microSD. Aucun installateur de carte n'est fourni.

### Corrections après relecture

- Une image invalide ne donne plus le droit d'effacer le slot. Lors d'une première installation, tous les octets de ota_0 doivent être à 0xFF et le champ du journal vierge. Une erreur de lecture fait échouer la procédure.
- Un secteur de 4 Kio à 0x12000 dans l'espace libre avant factory contient un enregistrement de reprise. Après sauvegarde et avant esp_ota_begin, on écrit et relit sa version, le digest de restauration et une somme SHA-256. Après interruption avec application invalide, seule une image autorisée du même digest peut être réinstallée. En première installation interrompue, ce digest désigne le candidat initial.
- Le journal se limite à la reprise de l'installation. Il ne commande aucun démarrage. Il ne gère pas les générations, ni une coupure au niveau de chaque bit NOR. Un enregistrement partiel invalide avec application illisible impose un diagnostic hors ligne. Une installation validée efface le secteur. Les tests ne couvrent pas les états électriques réels.
- Contrôle des erreurs de stat, préservation des temporaires existants, fflush et fsync côté cible, fermeture et relecture de la sauvegarde. Les deux noms de sauvegarde du catalogue restent prioritaires même au-delà de 64 fichiers. Un fichier temporaire résiduel doit être examiné sur ordinateur. Conserver une copie indépendante de la SD.
- Lecture intégrale de la charge applicative depuis la flash après écriture et avant lancement. Comparaison du SHA-256 recalculé avec le suffixe ESP-IDF autorisé. Le point d'entrée de l'installateur contrôle les adresses et tailles du Recovery, de ota_0, du journal et de otadata.

### Résultats hors carte

| Objet | Résultat |
|---|---|
| Application RISC-V ELF32 | 834208 octets pour le BIN, 738656 octets de marge dans factory |
| SHA-256 du BIN | b01d2863cd3df322b8513cdbdcd304e365e56865886da494383e00d77a47646a |
| Table de partitions SHA-256 | 72718003dfc4403284b89acb92bab0b1f6109d73310cf2da9f43fb0e58fa88ed |
| Bootloader standard | 23152 octets, seulement 1424 octets de marge |
| Vérifications statiques | En-têtes P4, XOR, SHA-256, MD5, partitions, otadata et version conformes |
| Dépendances locales | Six répertoires de pilotes comparés aux versions épinglées, identiques après normalisation des fins de ligne |

Le test hôte compile le même storage.hpp. Les deux séries de 100 alternances, avec les fichiers de référence puis avec les fichiers synthétiques, sont distinctes des 100 démarrages physiques à réaliser. Le banc injecte des erreurs de transfert à 0, 4096, 405504 et 806912 octets. Vérifications supplémentaires dans [les résultats](tests/results-r11.txt). Les API de flash, le redémarrage et la vérification d'image ESP-IDF sont remplacés par des doubles de test. L'interface LVGL et la durabilité FAT n'y sont pas exécutées.

### Conditions restantes avant essai matériel

1. Vérifier la révision, le partitionnement réel, les sauvegardes P4 privées et le secours USB ROM. Conserver le C6 inchangé. Valider les rails communs, le tactile, la SD, les délais de démarrage et le seuil d'alimentation. R1.1 ne mesure pas ce seuil.
2. R2 testé en émulation. Restent à qualifier sur carte le démarrage après veille, les coupures et la récupération ROM si factory est illisible.
3. Vérifier les profils de données. Le code Meck local appelle nvs_flash_init sur la NVS par défaut. Réserver mesh_nvs ne redirige pas ses écritures. La restauration du BIN ne restaure donc pas l'identité ni les réglages. Prévoir export logique, version, chiffrement et restauration par profil avant les essais avec données utilisateur.
4. Auditer les images invitées, les migrations et les actions persistantes. Le contrôle par empreinte ne confine pas une application privilégiée. Tester l'accès USB de secours en conditions dégradées avant de changer de table. Ne pas confondre GPIO35 et un bouton de menu.

Les essais du bootloader indépendant, la mesure DMA et l'intégration Muse restent hors de cette version. Les applications de référence ne sont pas incluses dans le Recovery.
