# Meck-P4 + Orbe sur TFT

Base Meck 0.9.3, 6034ffa. Profil tft-ble avec clavier K270, SX1262, écran 540 × 1168 HI8561, P4 antérieur à la révision 3, 16 Mio de flash. Le Bluetooth compagnon requiert un C6 déjà équipé d’ESP-Hosted. Aucune opération sur le C6.

Le rendu reprend les six en-têtes du projet gat45/p4 au commit 1879c1c. Le pilote MIPI autonome de ce projet ne doit pas être initialisé dans Meck. Meck conserve ses pilotes TFT, tactile et SPI. Le World Model observe uniquement les variations de mémoire et de durée de calcul de la page, en phase idle. Il ne prédit ni les paquets ni le contenu des messages. Aucun apprentissage n’est sauvegardé en flash. Le réseau 200 est élu si sa perte est inférieure à 98 % de celle du réseau 100 sur la fenêtre de comparaison. Le halo lié aux décharges est distinct du pulse de croissance.

Dans components/meshcore/meck_app.cpp, la tâche de priorité 3 dessert le compagnon et appelle g_the_mesh->loop(). P4SX1262Radio.h lit les indicateurs du SX1262 par SPI. Dans main/examples/lvgl_9_ui/main.cpp, la tâche LVGL de priorité 1 appelle lv_timer_handler sous verrou. La page effectue son calcul dans ce contexte à 5 Hz au maximum, sans appeler le pilote radio. Les priorités et les GPIO restent inchangés. Le temps de rendu et les pertes radio ne sont pas mesurés sur carte.

Le test tools/orbe-test/run.py utilise des doublures LVGL et conserve les fonctions de navigation extraites du code C++. Il vérifie activation, suspension, changement de page, reconstruction, état du modèle et navigation. frame.png provient du tampon RGB565 de la 50e image, avant mise à l’échelle par LVGL. Il ne montre pas une photo de la dalle.

## Choix de démarrage

Les deux tables launcher/partitions_dualmesh.csv de Mikhail-Za (5c22384) et pelgraine (7424d8b) donnent 0xAC0000 octets à ota_0 et 0x3A0000 à ota_1. Le lanceur du fork lit les .bin dans /sdcard/firmware, vérifie la taille et le premier octet, efface le slot sélectionné, puis copie les données. Le démarrage utilise esp_ota_set_boot_partition. Le mécanisme de retour au lanceur dépend de la configuration de rollback. La NVS standard est partagée. L’installation dans un slot occupé remplace son contenu. L’image complète inclut la table de partitions Meck et remplacerait celle de DualMesh. Ne jamais la sélectionner comme application. Le fork décrit un essai matériel sur Meck 0.7.1, pas cette version.

## Sources et limites

- https://github.com/pelgraine/Meck-P4/tree/6034ffa69de65f69433ae380f08d7cd0ae122f02
- https://github.com/gat45/p4/tree/1879c1c/firmware/orbe-tft
- https://github.com/pelgraine/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/tree/7424d8b
- https://github.com/Mikhail-Za/DualMesh-Boot-Launcher-for-LilyGo-T-Display-P4/tree/5c22384

Lecture ciblée du code, des variantes CI, des tables, des README, des rapports P4 et des tickets disponibles. Les tickets Meck 9, 12 et 15 sont clos. Les rapports historiques de gat45/p4 ne déterminent pas la configuration actuelle de Meck. Aucun essai physique de liaison BLE, réception, émission, mise en veille, appairage, démarrage ou changement de slot.
