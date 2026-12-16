# Rapport 2 — Un seul C6 pour Meck et Muse

**Décision au 16 décembre 2026.** Préparer une migration commune vers ESP-Hosted. Aucune écriture du C6 ou de la carte pendant cette étude. Le Wi-Fi de la version actuelle de Meck dépend d’ESP-AT. La condition préalable au changement du C6 est une version de Meck capable de fournir le même service Wi-Fi par ESP-Hosted.

## Pourquoi DualMesh seul ne résout pas la question

DualMesh sélectionne une application du P4. Les deux applications communiquent avec le même coprocesseur C6. Changer de slot ne change pas le programme exécuté par cette seconde puce.

| Fonction | Preuve dans le code | Conséquence |
|---|---|---|
| Compagnon Meck sur Wi-Fi | [SerialC6WiFiInterface.cpp](https://github.com/pelgraine/Meck-P4/blob/4ef6b54210e0cbdf5bfa9e2a7b2b990cf1261317/components/meshcore/SerialC6WiFiInterface.cpp#L355-L413) | La connexion au point d’accès et le serveur TCP dépendent de commandes AT. Conserver le port 5000 et le format des trames est nécessaire pour l’application MeshCore. |
| Interface Meck | [MeckUI.cpp](https://github.com/pelgraine/Meck-P4/blob/4ef6b54210e0cbdf5bfa9e2a7b2b990cf1261317/components/meshcore/MeckUI.cpp#L11470-L11482) et [meck_app.cpp](https://github.com/pelgraine/Meck-P4/blob/4ef6b54210e0cbdf5bfa9e2a7b2b990cf1261317/components/meshcore/meck_app.cpp#L932-L949) | Le profil Hosted masque la ligne Wi-Fi et l’initialisation historique attend un pointeur AT. Il faut modifier les deux chemins. |
| Lecteur Web Meck | [MeckWebFetch.cpp](https://github.com/pelgraine/Meck-P4/blob/4ef6b54210e0cbdf5bfa9e2a7b2b990cf1261317/components/meshcore/MeckWebFetch.cpp#L283-L315) | Il gère sa propre connexion AT. Un serveur MeshCore fonctionnel ne prouvera pas le bon fonctionnement du lecteur Web. |
| Muse | [Profil HarryNN0814](https://github.com/HarryNN0814/muse-gadget-sdk/blob/1e448e1b183d9f2cc4c5896a4c6778554bb06b93/esp32/devices/sdkconfig.muse-p4r-lcd43#L46-L65) et [initialisation](https://github.com/HarryNN0814/muse-gadget-sdk/blob/1e448e1b183d9f2cc4c5896a4c6778554bb06b93/esp32/main/app.c#L2583-L2593) | Le SDK utilise le Wi-Fi distant et NimBLE. L’identité est initialisée après la radio. Une interface graphique fonctionnelle ne valide pas l’association. |

Le [README Meck](https://github.com/pelgraine/Meck-P4/blob/4ef6b54210e0cbdf5bfa9e2a7b2b990cf1261317/README.md#L122-L123) prévient que son profil Hosted historique retire le Wi-Fi compagnon et le lecteur Web. Un projet voisin, [WadaMesh](https://github.com/ALLFATHER-BV/wadamesh/blob/main/TDISPLAY_P4_C6_FIRMWARE_PLAN.md), décrit une migration comparable. C’est une piste d’architecture. Sa réussite sur cette carte n’a pas été établie.

## Paramètres dont la compatibilité est vérifiable

Comparaison entre la [configuration de base Meck](preuves/Meck.config.txt) et la [configuration générée pour Muse](preuves/Muse.config.txt). Les nombres en début de ligne sont les numéros dans les fichiers de travail. La configuration Meck est celle du profil de développement Hosted, distincte du binaire officiel 0.7.1 actuellement en slot 0.

| Paramètre | Meck Hosted | Muse préparé |
|---|---|---|
| SDIO | Slot 1, 4 bits, 40 MHz | Slot 1, 4 bits, 40 MHz |
| Horloge / commande | GPIO18 / GPIO19 | GPIO18 / GPIO19 |
| D0 à D3 | GPIO14, 15, 16, 17 | GPIO14, 15, 16, 17 |
| Reset configuré | GPIO54, actif haut | GPIO54, actif haut |
| Bluetooth | NimBLE | NimBLE |
| Dépendance ESP-Hosted | [2.0.17 avec adaptation PSRAM](https://github.com/pelgraine/Meck-P4/blob/4ef6b54210e0cbdf5bfa9e2a7b2b990cf1261317/main/idf_component.yml#L19-L26) | [2.12.12 exigée par le fork](https://github.com/HarryNN0814/muse-gadget-sdk/blob/1e448e1b183d9f2cc4c5896a4c6778554bb06b93/esp32/main/idf_component.yml#L22-L32) |

L’accord sur les broches justifie de tenter le portage. La différence de versions demeure. Le candidat commun est ESP-Hosted 2.12.12 avec esp_wifi_remote 1.4.2, à valider sur les deux hôtes et sur le C6. Les piles en PSRAM de Meck et la priorité de l’audio doivent être réévaluées. Une version de bibliothèque installée sur le P4 ne renseigne pas sur celle réellement présente dans le C6.

## État de Muse natif

Le [profil d’origine](https://github.com/HarryNN0814/muse-gadget-sdk/blob/1e448e1b183d9f2cc4c5896a4c6778554bb06b93/esp32/devices/boardp4c6-vn.md) vise un écran ST7102, un tactile ST7123 et un codec ES8388. La LilyGO utilise le HI8561, son tactile et l’ES8311. Le [brouillon du portage](scripts/muse-native/) adapte l’affichage portrait, la lecture tactile, le son I²S, BOOT et l’avatar. Le cortex reçoit le mode, le niveau audio et les réactions de Muse.

Le [journal de configuration](logs/hbuild.log#L557-L573) indique la sélection de l’avatar personnalisé et du Wi-Fi Hosted. La compilation a été interrompue à la demande de l’utilisateur. Aucune image autonome, taille finale, mesure de mémoire, association BLE ni conversation native n’est attestée. Le SDK signalait l’absence de jeton. L’enrôlement doit se faire en privé, hors du dépôt.

Le profil neutralise les mises à jour Muse pouvant écraser le slot voisin. Le brouillon retire aussi un effacement automatique de NVS sur erreur dans les réglages Muse. Cela ne garantit pas l’isolation complète des données. La partition NVS reste partagée et tous les chemins de réinitialisation devront être contrôlés avant un essai.

## Conditions avant toute migration matérielle

1. **Porter le compagnon Wi-Fi de Meck.** Utiliser les événements Wi-Fi et DHCP, des sockets non bloquantes, une file d’émission bornée et un décodeur tolérant les lectures TCP fragmentées. Reprendre le protocole de [BaseSerialInterface et du transport historique](https://github.com/pelgraine/Meck-P4/blob/4ef6b54210e0cbdf5bfa9e2a7b2b990cf1261317/components/meshcore/SerialC6WiFiInterface.h#L1-L49). Une perte réseau ne doit pas bloquer la boucle LoRa.
2. **Conserver les parcours utilisateur.** Réactiver les préférences et l’adresse IP, vérifier la reconnexion, puis porter le lecteur Web et ses délais. Tester séparément le BLE et le Wi-Fi, puis leur alternance. Ne pas présumer que le clavier BLE piloté par AT fonctionnera.
3. **Mesurer les deux applications.** Vérifier les tailles signées, les marges, la révision du P4 et les adresses contre la [table actuelle](firmwares/dual-tft.csv). La variante K270 de référence dépasse les deux slots. Toute nouvelle table demanderait une décision séparée.
4. **Préparer le retour arrière.** Identifier effectivement le firmware du C6 et sa taille de flash, établir un accès de récupération, conserver des sauvegardes privées vérifiées des deux puces et des réglages. Le retour au seul slot 0 ne rétablirait pas ESP-AT. Aucun dump personnel n’est inclus ici.
5. **Valider sur matériel après autorisation.** Sur Meck, obtenir une IP, connecter MeshCore au port 5000, tester un échange aller-retour, la reconnexion et le lecteur Web, puis vérifier un échange LoRa indépendant. Sur Muse, tester association, micro, haut-parleur et réponse vocale sans relais USB. Alterner les slots sur plusieurs démarrages à froid en contrôlant les paramètres et les erreurs SDIO.

**Critère de décision.** Maintenir le C6 actuel tant que la compatibilité Wi-Fi Meck, le budget flash et le retour arrière ne sont pas démontrés. Ce dossier ne contient aucune instruction d’écriture du C6 à exécuter.
