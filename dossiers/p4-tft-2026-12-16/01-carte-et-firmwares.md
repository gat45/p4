# Rapport 1 — Carte, démarrages et images disponibles

Le 16 décembre 2026, le dernier contrôle de flash disponible montre un lanceur DualMesh, Meck TFT officiel 0.7.1 et Orbe TFT avec audio USB. Aucun essai de migration du C6 n’a été exécuté. Les preuves ci-dessous proviennent des essais antérieurs et des fichiers locaux.

## Ce qui a fonctionné sur la carte

| Observation | Preuve | Portée |
|---|---|---|
| Meck 0.7.1 charge l’accueil | [Journal de démarrage](logs/bothboot.log#L118-L186) | Le C6 s’initialise à 11,69 s, le SX1262 à 20,59 s et l’accueil se charge à 22,47 s. Aucun échange LoRa distant n’est démontré. |
| Le pilote de Meck a initialisé le C6 par la voie AT | [Code 0.7.1](https://github.com/pelgraine/Meck-P4/blob/0.7.1/main/examples/lvgl_9_ui/main.cpp#L5865-L5872) et [trace](logs/official-status.txt) | Le message suit le succès de `ESP32C6_AT->begin()`. La version exacte du logiciel du C6 n’a pas été lue. |
| Le mode compagnon Wi-Fi était désactivé | [Journal Meck](logs/official-status.txt#L7-L12) | `WiFi companion OFF (pref)`. Aucune preuve de bail DHCP, de connexion de l’application ou d’accès Web dans cet essai. |
| La voie Hosted n’a pas abouti sur un ancien essai | [Premier délai](logs/replug.log#L380) et [second délai](logs/replug.log#L738) | Deux délais de 20 091 ms. Ils sont compatibles avec un protocole différent et ne suffisent pas à exclure un problème de configuration SDIO. |
| Le dernier flash d’Orbe a été relu | [Vérification](logs/muse2verify.log) | Trois comparaisons réussies pour la table, Meck 0.7.1 et Orbe USB. Cette trace ne couvre pas toute la mémoire. |
| Le rendu accéléré et le cortex tournent | [Mesure Orbe USB](logs/muse2boot.log) | Une fenêtre indique 30,5 images/s, 16 399 µs de rendu, 100 cellules et 54 impulsions cumulées. Il s’agit d’une fenêtre courte, sans appel Muse autonome. |

Les essais de boucle USB antérieurs ont rapporté trois retours de 4 800 échantillons et un de 57 600, à 16 kHz. La capture brute de cette série n’est pas disponible dans les journaux archivés. Ces essais ne mesurent ni l’intelligibilité du haut-parleur, ni la qualité du micro, ni une réponse du service Muse.

## Pourquoi aucun échange direct d’images n’est sûr

Les commentaires historiques du CSV décrivent l’ancienne disposition. Les valeurs des lignes de partition sont confirmées par le binaire. La [table personnalisée](firmwares/dual-tft.csv) réserve 6 815 744 octets au slot 0 et 8 257 536 au slot 1. Le nom historique `meshtastic` désigne la partition OTA 1. Les adresses de départ sont respectivement `0x100000` et `0x780000`. Le lanceur occupe la partition factory. Les données `mesh_nvs` et `mesh_fs` commencent à `0xF60000` et `0xF70000`.

| Application seule | Taille en octets | Marge en slot 0 | Marge en slot 1 |
|---|---:|---:|---:|
| Meck 0.7.1 | 6 543 184 | +272 560 | +1 714 352 |
| Meck 0.8.1 TFT sans clavier | 7 966 128 | −1 150 384 | +291 408 |
| Meck-Orbe K270 BLE avec clavier | 9 088 656 | −2 272 912 | −831 120 |
| Orbe USB muse2 | 384 864 | +6 430 880 | +7 872 672 |
| Muse natif avec Orbe | Inconnue | À mesurer | À mesurer |

Les [tailles sont recalculables](preuves/tailles.tsv). La variante K270 vise un clavier différent. Même en slot 1, elle dépasse la capacité de 831 120 octets. Pour le futur Meck sans clavier, il faudra mesurer sa propre image. Son poids ne se déduit pas de celui de la K270. Les images fusionnées, le lanceur et les fichiers de partition ne sont pas des applications à comparer à ces plafonds.

## Régression 0.8.1

Le [premier essai](logs/originalboot.log#L110) contient six lignes de reset `HP_SYS_HP_WDT_RESET`. Le [second](logs/slot.log#L104-L121) en contient une. Le second reset survient 1,22 s après l’affichage de la version. L’accueil de la 0.7.1 revient [dans le même journal](logs/slot.log#L313). Le changement conjoint de lanceur et de slot interdit d’attribuer la panne à une cause unique. Voir le [rapport en anglais](Meck-P4-watchdog-EN.md).

## Limites de l’archive

Les images historiques comprennent des versions défaillantes et de précédentes dispositions de flash. Les conserver permet de reproduire les comparaisons. Elles ne constituent pas une procédure d’installation. L’image autonome de 315 088 octets précède la version USB. La version intermédiaire audio1 n’a pas été retrouvée comme binaire distinct dans les répertoires de travail. Le code source reste accessible dans l’[historique Git](https://github.com/gat45/p4/commit/bca78b3).

Le relevé historique [meck-release-check.log](logs/meck-release-check.log) calcule ses marges sur une ancienne table DualMesh. Les marges de ce rapport sont calculées sur dual-tft.bin, dernière table relue et vérifiée.
