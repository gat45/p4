# P4 Recovery TFT — audit et plan de migration

17 décembre 2026 · LILYGO T-Display P4 TFT sans clavier · 16 Mio de flash · 32 Mio de PSRAM

**Décision proposée.** Garder un Recovery permanent en partition factory et une seule application résidente. La microSD contient la bibliothèque et les sauvegardes. Une sélection de la même application démarre directement le binaire installé. Un changement d'application réécrit la flash. Le retour au menu ne doit dépendre ni du C6, ni de la carte SD, ni du succès du dernier démarrage.

**État.** Étude et mesures de compilation. Le prototype compilé comporte encore deux emplacements. Aucun binaire de cette étude ne valide le nouveau plan sur carte. Ce document ne constitue pas une procédure de flash.

## 1. Périmètre et preuves

- [DualMesh, fork pelgraine, révision 7424d8b](https://github.com/pelgraine/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/tree/7424d8b749ee900e8f9c840ef61efeb843b9c1cc) fournit le menu LVGL et un lancement à usage unique fondé sur le rollback. Une application qui confirme son démarrage peut changer ce comportement. Aucun ordonnanceur radio n'est requis.
- [Meck v0.9.2, révision eb3baaa](https://github.com/pelgraine/Meck-P4/tree/eb3baaa16c94a4403279fa5b52551761a45dd6c2) sert de base au profil local TFT sans clavier, Wi-Fi ESP-AT, SX1262. Confirmer la radio physique avant installation. Le [tag LR2021](https://github.com/pelgraine/Meck-P4/releases/tag/v0.9.3-LR2021-fish) concerne une autre radio. Ne pas sélectionner une version sur son seul numéro.
- [Meck nº 21](https://github.com/pelgraine/Meck-P4/issues/21) signale une boucle watchdog de la 0.8.1 TFT sous DualMesh. Ticket ouvert sans commentaire lors du contrôle. La cause reste inconnue. Ce signalement ne valide ni n'invalide la 0.9.2.
- [LilyGO nº 39](https://github.com/Xinyuan-LilyGO/T-Display-P4/issues/39) signale un redémarrage lors de l'activation du C6. [LilyGO nº 38](https://github.com/Xinyuan-LilyGO/T-Display-P4/issues/38) concerne une variante AMOLED sous Arduino. Ces observations ne démontrent pas la cause du watchdog Meck. Vérifier le schéma par révision avant de choisir une broche.
- [Launcher 3.1.0, partitionCrawler](https://github.com/bmorcelli/Launcher/blob/3.1.0/src/partitioner.cpp#L1042-L1123) peut migrer une application OTA vers factory. Exclure ce binaire du catalogue et auditer toute fonction de repartitionnement ou de mise à jour automatique des candidats.
- [Launcher PR 513](https://github.com/bmorcelli/Launcher/pull/513) motive le montage différé de la SD. Le cas SPI vers SDMMC décrit sur une autre carte doit être testé sur P4. Voir aussi les discussions sur [la sauvegarde](https://github.com/bmorcelli/Launcher/issues/514) et [le remplacement d'une application](https://github.com/bmorcelli/Launcher/issues/492).
- [Bootloader ESP-IDF 5.5.4](https://docs.espressif.com/projects/esp-idf/en/v5.5.4/esp32p4/api-guides/bootloader.html), [OTA](https://docs.espressif.com/projects/esp-idf/en/v5.5.4/esp32p4/api-reference/system/ota.html) et [tables de partitions](https://docs.espressif.com/projects/esp-idf/en/v5.5.4/esp32p4/api-guides/partition-tables.html) servent de références. L'architecture factory + ota_0 exige une validation spécifique. Elle ne fournit pas deux copies OTA et ne convient pas à l'anti-rollback matériel ESP-IDF.

## 2. Mesures et écarts du prototype

Compilation locale sous ESP-IDF 5.5.6, révision a45de8ccca14543ede6e6342f1e16931a9c601ac avec modifications locales. L'identifiant embarqué est a45de8cc-dirty. Les empreintes identifient ces résultats locaux distincts des distributions officielles. Elles ne démontrent ni leur authenticité ni un démarrage réussi.

| Image locale | Octets | SHA-256 |
|---|---:|---|
| Recovery à deux emplacements | 858288 | fa4b86de1077ec0072eb7aa76ac64feb66078db8a279f632d4587d6d05d75ed4 |
| Meck 0.9.2 TFT Wi-Fi modifié | 7965664 | b0c25dff50a4319b4e45c5ba1464e24128738d601984fdafb7ffdba485149a6a |
| JARVIX, squelette TFT | 810992 | 30c6bc43a463857e44a926e709511df344e15eee1d8d83c2271d5128b430bddf |

Meck dépasse 7 Mio de 625632 octets. La marge théorique de factory avec le prototype actuel serait de 714576 octets. Le squelette JARVIX ne permet pas de dimensionner un agent complet. Les modèles et historiques resteront sur SD.

Dans le prototype local, main/main.cpp vérifie deux adresses fixes dans SlotPartition et quitte avant de créer le menu si un emplacement manque. EraseOtadata dépend aussi des deux emplacements. Le programme initialise ConfigXl9535 et la SD avant la console série. Le pilote LilyGO local commute kEsp32c6En pendant cette séquence. La console ne sait que lister et lancer les deux images. L'installation utilise encore esp_partition_erase_range et esp_partition_write. Remplacer le CSV seul rendrait le menu inutilisable.

## 3. Plan de flash à valider

| Zone | Début | Fin exclue | Taille |
|---|---|---|---:|
| Bootloader, table, NVS système, otadata et PHY | 0x000000 | 0x020000 | 128 Kio |
| Recovery factory | 0x020000 | 0x1A0000 | 1,5 Mio |
| Application ota_0 | 0x1A0000 | 0xF20000 | 13,5 Mio |
| Données persistantes | 0xF20000 | 0x1000000 | 896 Kio |

Ces enveloppes totalisent 16 Mio. Les applications sont alignées sur 64 Kio. Définir les sous-partitions après inventaire des usages NVS, SPIFFS, FAT et des adresses codées en dur. Une application qui ouvre la NVS par défaut ne bénéficie pas automatiquement de l'isolation. Adapter ses appels ou refuser son installation. Ne jamais formater en réponse à une erreur de montage. Cette disposition requiert une migration initiale distincte d'une installation ordinaire.

## 4. Chemins de démarrage et récupération

1. Au démarrage normal, afficher le menu permanent sans compte à rebours. Prévoir un chemin série minimal avant l'écran, le tactile et la SD. Éviter tout démarrage radio et toute impulsion sur EN du C6. Mesurer le signal sur la révision réelle.
2. Prototyper une sélection à usage unique dans le bootloader. Consommer cette autorisation avant de passer la main. En cas d'état ambigu, d'image incomplète ou de watchdog, revenir au Recovery. Traiter séparément le réveil de veille et le redémarrage volontaire de Meck.
3. Vérifier sur le schéma un accès de secours indépendant de l'application. Ne pas confondre une broche de sélection du mode ROM avec une touche de menu. Documenter aussi la restauration USB ROM si factory ou la table sont endommagées.
4. Si le C6 est absent, si la SD manque ou si l'écran échoue, permettre au minimum le diagnostic et le démarrage d'une image validée. Un périphérique en panne électrique sur une alimentation partagée peut néanmoins empêcher tout démarrage.

## 5. Installation et données

- Monter la SD à la demande. Prévoir /P4/firmware/<id>/app.bin et manifest.json, /P4/backups/, /P4/settings/, /P4/logs/ et /P4/models/. Ne pas distribuer les sauvegardes privées.
- Contrôler identité, version, type applicatif, taille exacte, révision P4, TFT, clavier, radio, protocole C6, schéma de données et SHA-256. Vérifier une signature du manifeste contre une clé de confiance pour les distributions. Refuser les fichiers fusionnés, les images de bootloader, les tables et les firmwares capables de remplacer le Recovery sans autorisation.
- Vérifier l'alimentation sous charge, la place libre et la lisibilité de la SD. Sauvegarder application et données dans une nouvelle génération, fermer, relire et valider avant tout effacement. Conserver la sauvegarde précédente. Interdire les écritures concurrentes depuis USB.
- Maintenir factory comme démarrage de secours. Journaliser les phases avec deux enregistrements versionnés et contrôlés. Évaluer esp_ota_begin, esp_ota_write et esp_ota_end depuis factory sur la configuration exacte. Vérifier intégralement la flash avant de rendre l'image sélectionnable. Ne jamais écrire dans factory, la table ou le bootloader depuis l'installateur ordinaire.
- En cas de coupure, revenir au menu et proposer une restauration vérifiée. Un emplacement unique ne permet pas de conserver l'ancienne application en flash pendant l'écriture. Sans SD valide, une réinstallation USB sera nécessaire si l'image a été détruite.
- Le contrôle de l'installateur ne confine pas le code exécuté. Un firmware privilégié peut modifier la flash. Limiter le catalogue aux images auditées. Ne programmer aucun eFuse dans cette phase.

## 6. Jalons et critères de passage

| Étape | Travail | Preuve attendue |
|---|---|---|
| R0 | Inventorier P4, radio, C6, stockage et état de sécurité en lecture seule | Deux lectures P4 concordantes, sauvegardes privées et procédure de retour vérifiée avant migration |
| R1 | Figer le SDK, les correctifs et les dépendances, reconstruire le menu mono-emplacement | Compilation propre et table générée contrôlée, aucun accès requis à ota_1 |
| R2 | Valider le retour au menu | Reset, watchdog, image confirmée puis bloquée, veille, écran et tactile absents |
| R3 | Installer et restaurer depuis SD | Rejets des mauvais BIN, SD pleine ou retirée, coupures à chaque phase et reprise vérifiée |
| R4 | Isoler les données et le journal | 100 alternances simulées sur images réelles, contrôle des paramètres et des bornes d'écriture |
| R5 | Tester les voies de secours | Console avant périphériques, fonctionnement sans SD et sans réponse du C6 |
| R6 | Après accord matériel, qualifier Meck TFT | Démarrage, GPS, LoRa, MeshCore, Wi-Fi ESP-AT et retour au menu, sans mise à jour C6 |
| R7 | Fournir un SDK de firmware personnalisé | Application témoin indépendante, manifeste validé et restauration Meck |

Les essais antérieurs sur images synthétiques et redémarrages simulés ne satisfont pas R4. Les essais physiques restent à faire. La migration ESP-Hosted, le SNN sur C6 et l'intégration de l'agent sont hors de ce périmètre.

## 7. Limites de l'enquête

État des sources au 17 décembre 2026. Vérification ciblée des dépôts, versions, tickets et références ci-dessus, complétée par la lecture du prototype local. Les tickets constituent des observations, les mesures portent sur les fichiers compilés. Aucun test de coupure physique, aucune migration, aucun flash P4 ou C6 dans cette étude.
