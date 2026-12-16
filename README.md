# Meck-P4 0.9.3 avec Orbe sur la dernière page TFT

[Sources](firmware/meck-orbe-tft) · [Binaires et empreintes](firmware/meck-orbe-tft/dist) · [Tests](firmware/meck-orbe-tft/dist/tests.log)

![Rendu 192 × 192 sur hôte](firmware/meck-orbe-tft/dist/frame.png)

Ce profil cible le LilyGO T-Display P4 TFT HI8561, SX1262, clavier K270 et compagnon BLE par ESP-Hosted sur C6. Le lanceur DualMesh v0.2.0 exige un P4 révision 1.x. La connexion BLE dépend du firmware déjà installé sur le C6.

Depuis Accueil, balayer vers la droite pour ouvrir Orbe. Le calcul reprend à chaque visite. Les poids appris restent en RAM. Tests de navigation simulés et compilation ESP-IDF 5.5.6. Validation sur carte à effectuer.

## Installation

- Avec [DualMesh v0.2.0](https://github.com/Mikhail-Za/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/releases/tag/v0.2.0), choisir le fichier finissant par -app.bin pour le slot 0. Le slot 1 est trop petit. Depuis la carte SD FAT32, placer le fichier dans /firmware et sélectionner le slot 0. L’installation remplace le contenu du slot. Le lanceur peut demander un appui long.
- Pour une installation USB directe de DualMesh et de Meck, utiliser le lanceur fusionné officiel à 0x0 et Meck -app.bin à 0x100000. Cette opération remplace le système et peut effacer les réglages NVS. Vérifier la révision, la flash de 16 Mio et les empreintes avant installation.
- Le fichier Meck -merged.bin est uniquement destiné à une installation autonome à 0x0. Il remplace la table DualMesh.

## Recompiler la variante

Base [pelgraine/Meck-P4](https://github.com/pelgraine/Meck-P4/tree/6034ffa69de65f69433ae380f08d7cd0ae122f02), adaptation locale 4ef6b54. Les anciens binaires du fabricant et les exemples de débogage externes à cette cible sont exclus. Le patch dans dist permet aussi de réappliquer les changements sur la base complète.

Dans un terminal ESP-IDF 5.5.6 avec la cible ESP32-P4, depuis la racine du dépôt cloné sous Git, exécuter sous Bash

~~~sh
git submodule update --init --recursive -- firmware/meck-orbe-tft/components
cd firmware/meck-orbe-tft
python tools/orbe-test/run.py
cat tools/ci/sdkconfig.base tools/ci/variants/tft-ble.conf > sdkconfig
echo CONFIG_ESP32P4_SELECTS_REV_LESS_V3=y >> sdkconfig
idf.py -DPROJECT_VER=4ef6b54 build
~~~

Le test hôte nécessite GCC natif. L'application est build/t-display-p4.bin. Les six fichiers du moteur proviennent de [gat45/p4](https://github.com/gat45/p4/tree/1879c1c/firmware/orbe-tft/main/orbe).

### Produire une image USB unique hors ligne

Télécharger dualmesh-launcher-merged.bin depuis la [publication officielle v0.2.0](https://github.com/Mikhail-Za/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/releases/tag/v0.2.0). Depuis le répertoire firmware/meck-orbe-tft/dist, utiliser Python 3.

~~~sh
python assemble_dualmesh.py dualmesh-launcher-merged.bin DualMesh-Meck-Orbe-TFT-usb.bin
~~~

Le script vérifie les empreintes des deux entrées et du résultat. Il ne flashe rien. L’image obtenue est pour USB à 0x0 sur P4 v1.x à flash 16 Mio, jamais pour un slot. Son installation écrase le firmware, la table de partitions et les paramètres NVS. Le lanceur est dans factory, Meck dans le slot 0. Le C6 est indépendant.
