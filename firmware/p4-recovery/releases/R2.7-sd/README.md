# P4 Recovery R2.7 — images microSD

> **Archive pour partitions.csv uniquement.** Meck R2.7 utilise la NVS à 0xf20000. Ne pas installer sur partitions-live.csv (0xf60000). La commande python verify_bundle.py --live doit le refuser.

Ce dossier fournit deux applications autonomes reconnues par le catalogue du
Recovery. Copier le contenu de `microSD/` à la racine d'une carte FAT32, sans
formater la carte :

```text
/P4/firmware/MECK092.bin
/P4/firmware/JARVIX.bin
```

Dans le menu Recovery, sélectionner une image, puis maintenir l'action
d'installation jusqu'à la confirmation. Le Recovery sauvegarde l'application
active sur la carte avant de la remplacer. Les images ici sont des **BIN
applicatifs**, pas des images fusionnées : ne pas les écrire à l'adresse `0x0`
avec esptool.

## MECK092.bin

- Meck-P4 v0.9.2, TFT HI8561, radio SX1262, profil Wi-Fi ESP-AT.
- Construction locale avec watchdog et NVS dédiée `mesh_nvs`; ce n'est pas le
  binaire officiel de la page Releases.
- Conçu pour laisser le firmware du C6 inchangé en ESP-AT. La connexion Wi-Fi
  et MeshCore restent à valider sur cette carte après installation.
- Source de référence du portage : commit `eb3baaa` de Meck-P4; image compilée
  et qualifiée sous Recovery R2.3/R2.7 en simulation.
- Taille : 7 965 984 octets. SHA-256 du fichier :
  `a88dc8089e6730b2f13c2feab8541b66083068be323b6a48f7c65b7bc2ce90ae`.

## JARVIX.bin

- Image de démonstration JARVIX TFT, 810 992 octets.
- C'est un squelette de démarrage destiné à valider le second firmware et le
  multiboot; ce n'est pas encore l'agent SNN/LLM complet.
- SHA-256 du fichier :
  `30c6bc43a463857e44a926e709511df344e15eee1d8d83c2271d5128b430bddf`.

Le Recovery vérifie le digest SHA-256 embarqué et la taille contre son
catalogue local avant toute écriture. Les sommes complètes figurent dans
`SHA256SUMS`; `verify_bundle.py` revérifie l'intégrité et l'autorisation des
deux images à partir de `main/storage.hpp`.

## Limites de validation

La campagne ESP-EMU teste le remplacement et le retour après coupure avec ces
images. Elle ne simule ni le matériel radio ni le démarrage physique de Meck.
Le C6 n'est ni reprogrammé ni modifié par ce paquet.
