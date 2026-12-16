# Orbe TFT pour LilyGO Tâ€‘Display P4

Ce firmware autonome cible lâ€™Ã©cran TFT HI8561 de 540 Ã— 1168 avec MIPIâ€‘DSI. Le panneau AMOLED RM69A10 utilise un autre pilote. Le profil cible les ESP32â€‘P4 de rÃ©vision 1.x. ESPâ€‘IDF 5.5 sÃ©pare les binaires destinÃ©s aux rÃ©visions antÃ©rieures Ã  3.0 et aux rÃ©visions 3.x.

Lâ€™Orbe utilise le cortex du portage Museâ€‘Spykeâ€‘Orbe et son rendu Ã  onze faces. Les dÃ©charges dÃ©terminent le sens de rotation et lâ€™onde colorÃ©e. Un anneau plus grand marque le passage de 100 Ã  200 neurones lorsque le rÃ©seau candidat rÃ©duit lâ€™erreur. Le World Model observe la RAM, la taille des blocs libres et le temps de calcul. Le cortex et le World Model sauvegardent leurs paramÃ¨tres dans NVS.

## Muse par USB, version orbe-muse2

Le P4 traite le son ES8311 en 16 kHz. Un hôte Linux déjà associé à Muse exécute [Muse Gadget SDK](https://github.com/facebookincubator/muse-gadget-sdk/tree/be4e64be5bcc62bda6fe11fc85cce82868651536/linux) et assure la connexion au service. Le C6 reste disponible pour le profil Wi-Fi de Meck au prochain démarrage du slot 0. Le P4 seul fonctionne en boucle locale. Il n’annonce aucun service BLE Muse.

Avec Python 3, pyserial et le P4 déjà démarré, fermer le moniteur série puis exécuter le test local. Remplacer le port selon le système.

```sh
python bridge/muse.py COM4 --probe
```

Sous Linux, après association de l’hôte via le SDK et vérification avec `musegadget info`, utiliser le port du P4 et l’identifiant de la VM Muse louée. Un appel vocal peut remplacer un autre appel actif.

```sh
python3 bridge/muse.py /dev/ttyUSB0 --vm-id "$MUSE_VM_ID"
```

Maintenir BOOT 350 ms puis parler au repère cyan pendant trois secondes au maximum. Relâcher pour transmettre à Muse si le relais est actif. Le violet indique l’attente, l’orange la lecture et le rouge une erreur. Hors connexion, la carte rejoue localement la prise. Le relais utilise des fichiers anonymes en mémoire sous Linux. Il attend la fin de la réponse avant lecture, avec une limite de trente secondes par appel. L’USB utilise 460800 bauds dans l’application et 115200 au démarrage.

Test de format hors ligne avec le répertoire `linux/src` du SDK dans PYTHONPATH via `python bridge/test_muse.py`. Le test USB envoie une tonalité synthétique. L’appel en ligne reste à valider sur un hôte associé.

Le binaire `artifacts/orbe-muse2.bin` contient uniquement l’application. Le slot 1 de notre table DualMesh personnalisée commence à `0x780000`. Vérifier sa propre table avant toute écriture.

## Compilation

Depuis ce dossier, dans un environnement ESPâ€‘IDF 5.5.6 actif.

```sh
idf.py -B build -DPROJECT_VER=orbe-muse2 -DIDF_TARGET=esp32p4 build
```

Le fichier `build/flasher_args.json` indique les adresses de lâ€™image autonome. Un appareil dÃ©jÃ  Ã©quipÃ© dâ€™un lanceur ou dâ€™un firmware doit Ãªtre vÃ©rifiÃ© avant de modifier sa table de partitions.

## Sources

- `hi8561_driver.*` et les paramÃ¨tres du panneau proviennent de [Meck-P4 au commit 6034ffa](https://github.com/pelgraine/Meck-P4/tree/6034ffa69de65f69433ae380f08d7cd0ae122f02/components/private_library). Les notices sont conservÃ©es.
- Le cortex, le rendu et le World Model reprennent les bases de [Museâ€‘Spykeâ€‘Orbe au commit 8db3a1a](https://github.com/gat45/muse-spyke-orbe/tree/8db3a1a11bf06d1b8288e1f367f760709ffc0a4b/firmware).
