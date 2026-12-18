# R2.9 sur le LILYGO T-Display P4 TFT · 18 décembre 2026

**Recovery fonctionnel, Meck bloqué avant l'accueil.** Ces essais physiques
remplacent le statut préliminaire de R2.9. Le retour au menu a été contrôlé
sur la console. L'aspect de l'écran et le tactile sur carte n'ont pas fait
l'objet d'une vérification visuelle au cours de cette série.

## Matériel et installation

Le premier inventaire Windows signalait deux COM4. Le CH343 était en erreur.
Aucune ouverture de ce port avant retrait de l'autre carte et réénumération.
Contrôles avant écriture sur le CH343 unique avec esptool 5.3.0
à 460 800 bauds, identité du P4 rev. 1.0, flash de 16 Mio, table réelle,
bootloader R2 et anciennes images reconnues par empreinte.

| Zone | Adresse | Taille installée | Contrôle |
|---|---|---:|---|
| Meck 0.9.2 TFT Wi-Fi ESP-AT | 0x780000 | 7 839 920 o | vérifié |
| Recovery 0.2.9-tft | 0x20000 | 875 168 o | vérifié |

Les deux fichiers correspondent à [SHA256SUMS](../SHA256SUMS).
Contrôle MD5 des deux images en flash et comparaison de trois zones
avant et après écriture, **avant le premier reset**. Les intervalles
[0, 0x20000), [0x100000, 0x780000) et [0xf60000, 0x1000000) étaient
identiques. La table est restée identique octet par octet. Aucun flash
du C6. Le démarrage normal utilise le ticket R2 et les métadonnées OTA.
Meck tente son initialisation habituelle du C6 par SDIO.

## Essais à 115 200 bauds

Après démarrage du Recovery, contrôler la version et la taille avec
`list`. Envoyer `boot` une seule fois. Laisser tourner pour A et B.
Pour C, reset matériel par RTS 12 s après la commande, pendant Meck.
Dans chaque cas, vérifier le ticket consommé une seule fois, le retour
`factory only`, le démarrage du Recovery et sa réponse à `list`.

| Essai | SDIO | Radio et DMA | Retour confirmé |
|---|---|---|---|
| [A · démarrage](r29-serial.log) | 0x107 | SX1262 initialisé, 60 échecs RX DMA, abort | 27,3 s |
| [B · reproduction](r29-repro.log) | 0x107 | même séquence, 60 échecs RX DMA, abort | 26,8 s |
| [C · reset physique](r29-manual.log) | 0x107 | reset avant la phase radio | 19,7 s |

Les temps incluent le chargement de Meck, le redémarrage, l'attente de
la console et la vérification de l'image. Le préfixe indique les secondes
depuis la commande. Les journaux sont filtrés. Seules les deux premières
erreurs DMA de chaque essai sont détaillées, le compteur final prend en
compte toutes les lignes reçues. Le compteur fatal inclut deux marqueurs
du même arrêt. Les lignes en anglais sans préfixe IDF décrivant le reset
manuel et la confirmation de la liste sont ajoutées par le moniteur hôte.
Aucun contenu NVS, secret Wi-Fi ou message MeshCore n'est publié.

## Mesures concordantes A et B, en octets

| Point de mesure | Interne 8 bits libre | DMA interne libre | Plus grand bloc DMA | Minimum DMA | PSRAM libre |
|---|---:|---:|---:|---:|---:|
| Entrée de Meck | 208203 | 169927 | 86016 | 137896 | 23995012 |
| Avant SDIO | 204275 | 165999 | 86016 | 132940 | 22731964 |
| Avant radio | 143875 | 105599 | 40960 | 73220 | 20772676 |
| Avant MeshCore | 143875 | 105599 | 40960 | 72652 | 20772676 |
| Avant l'interface | 119599 | 81323 | 31744 | 49228 | 16109908 |

Les deux premières colonnes se recouvrent. Aucun relevé à l'instant précis
de l'échec. Ne pas additionner ces colonnes ni extrapoler la RAM à l'accueil.

## Diagnostic et limites

- **Wi-Fi** — La lecture directe CMD52 du registre CCCR 0x03 échoue
  avec 0x107 avant la validation de la fonction 1. Le pilote ne passe
  pas à la communication AT. Le réglage WiFi Companion était aussi désactivé.
  Pas d'association IP ni d'essai TCP. La microSD se monte sur les trois
  démarrages. R2.8 échouait plus tard, pendant CMD53. L'absence de pile
  Hosted ne suffit donc pas. Relever les délais entre la mise en service,
  l'activation de la fonction et la première lecture, puis tester une
  reprise bornée côté P4. Vérifier la fréquence réelle du bus.
- **LoRa** — Le SX1262 démarre, puis les paramètres sauvegardés passent à
  869,618 MHz, 62,5 kHz, SF8, 4/8. Les lectures échouent pendant la création
  de l'interface. Aucun échange radio validé. Aucun message de test émis.
- **Mémoire et arrêt** — La PSRAM passe son autotest. La NVS isolée
  renvoie 0. Peu après le relevé avant interface, le pilote SPI échoue
  à allouer son tampon de réception. Les [adresses décodées](decoded.txt)
  avec l'ELF correspondant situent l'arrêt dans lock_init_generic,
  locks.c ligne 77. La création du mutex échoue lors du fopen de
  voice_inbox_load. La trace indique un abort, sans preuve de déclenchement
  du watchdog ni d'une boîte vocale corrompue. Le profil utilise malloc
  pour LVGL et préfère la RAM interne pour les petites allocations jusqu'à
  1024 octets. Vérifier cette hypothèse en isolant les allocations LVGL
  en PSRAM et en mesurant chaque création d'écran et les échecs d'allocation.
  La pile LVGL en PSRAM ne déplace pas les objets graphiques.

## Contrôle hors ligne ORBE Voice

[Résultats](voice-layout.txt) pour orbe_voice_p4_2026-12-18.
Les six empreintes correspondent. L'application de 2 816 064 octets
est une image P4 DOUT valide. Le script autonome et l'image fusionnée
remplacent la table et le bootloader. Même l'application seule à 0x10000
recouvrirait les métadonnées OTA, phy_init, les secteurs de travail R2,
tout le Recovery et le début du slot 0. Le binaire de Meck à 0x780000
est hors de la plage de l'image fusionnée, mais sa partition ne serait
plus décrite par la table active. Le sélecteur R2 actuel n'autorise
que OTA_1 comme invité et le catalogue ne connaît pas cette empreinte.
Aucun flash ni test de démarrage d'ORBE Voice. Ne pas lancer flash.cmd
sur ce montage.

## Vérification hors ligne depuis firmware/p4-recovery

```powershell
python tests/check_at29.py
python tests/check_r29_hardware.py
python tests/check_voice_layout.py <dossier-orbe_voice_p4_2026-12-18>
```

Le dernier contrôle nécessite le paquet autonome local. Les deux premiers
utilisent les fichiers du dépôt. Un succès du test de traces signifie
que les échecs documentés ont bien été reproduits dans les captures.
