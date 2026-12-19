# Meck 0.9.2 TFT Wi-Fi — audit local du 19 décembre 2026

## Ce que montre le P4 R2.12

Le journal filtré du 19 décembre indique CMD52 0x107 puis AT_OK à 10 h 14 min 26 s. Association, IP et déconnexion à 10 h 14 min 31 s, nouvelle association puis IP et serveur TCP à 10 h 14 min 36 s. Aucun événement de panne DMA relevé pendant ce démarrage. Le filtre ne conserve pas le SSID. Le silence série ultérieur ne démontre ni le débit ni la continuité de la connexion.

Voir aussi la [version R2.13](artifacts/R2.13-live/README.md).

## Correction expérimentale, sans installation

Meck v0.9.2, components/meshcore/SerialC6WiFiInterface.cpp, pollSDIO et drainLines. Le tampon de flux de 180 octets était traité uniquement à la fin de +IPD. La variante traite le tampon plein avant le prochain octet et réutilise le même espace. Elle découpe aussi les lectures dépassant 2048 octets, ignore les +IPD vides, vérifie la valeur sentinelle IRQ, supprime deux impressions par paquet/trame et distingue l’absence de réseau configuré des erreurs de mode et de connexion. Aucun changement de fréquence SDIO, de configuration radio ou de stockage.

Sur hôte, huit trames de 172 octets dans un seul +IPD donnent 1/8 avant, 8/8 après. 154 combinaisons supplémentaires contrôlent les octets et leur ordre sur 16 trames. La source SDIO est simulée. La file reste limitée à 16 trames. La taille maximale effectivement fournie par le C6 et les gains de débit sur carte restent à mesurer.

Depuis firmware/p4-recovery avec les outils de R2.12, utiliser un répertoire de sortie neuf.

    python guest/build_at212.py E:/P4-1217/m092 E:/P4-1217/bm092 E:/P4-1217/stream213 --stream-test
    python tests/wifi_stream.py E:/P4-1217/m092 E:/P4-1217/stream213

Application expérimentale de 7 836 832 octets (+80). SHA-256 b58a4da7ab95404926dea53d7d504933abf66929511721c7dfd0365140022122.
Le catalogue du Recovery installé ne comprend pas cette empreinte. Ne pas installer ce prototype seul. La compilation normale sans option conserve R2.12.

## Priorités relevées avant R2.13

1. Dans meck_app.cpp, meck_apply_pending_wifi et g_the_mesh->loop partagent la tâche. connectWiFi peut attendre 15 s dans CWJAP. Mesurer le plus long intervalle entre deux passages MeshCore lors d’une reconnexion et transformer les attentes en étapes non bloquantes avec un seul propriétaire SDIO.
2. Corréler les événements AT avec la déconnexion initiale avant de supprimer une éventuelle double association. Vérifier le SSID réellement associé avant de réutiliser une connexion.
3. Dans checkRecvFrame, vérifier le retour de send_packet pour la charge utile et le statut SEND FAIL avant de compter une livraison. Éviter les doublons en cas de réponse tardive.
4. Dans MeckUI.cpp, mesurer le coût des mises à jour périodiques de labels inchangés et de la reconstruction de la boîte de réception. Ne modifier que les éléments dont les données changent. La pile LVGL et ses allocations sont déjà en PSRAM dans R2.12.
