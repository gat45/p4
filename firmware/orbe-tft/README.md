# Orbe TFT pour LilyGO T‑Display P4

Ce firmware autonome cible l’écran TFT HI8561 de 540 × 1168 avec MIPI‑DSI. Le panneau AMOLED RM69A10 utilise un autre pilote. Le profil cible les ESP32‑P4 de révision 1.x. ESP‑IDF 5.5 sépare les binaires destinés aux révisions antérieures à 3.0 et aux révisions 3.x.

L’Orbe utilise le cortex du portage Muse‑Spyke‑Orbe et son rendu à onze faces. Les décharges déterminent le sens de rotation et l’onde colorée. Un anneau plus grand marque le passage de 100 à 200 neurones lorsque le réseau candidat réduit l’erreur. Le World Model observe la RAM, la taille des blocs libres et le temps de calcul. Le cortex et le World Model sauvegardent leurs paramètres dans NVS.

Cette version fonctionne sans réseau. Les services vocaux Muse, le Wi‑Fi du C6, le tactile et le casque restent à porter.

## Compilation

Depuis ce dossier, dans un environnement ESP‑IDF 5.5.6 actif.

```sh
idf.py -B build -DIDF_TARGET=esp32p4 build
```

Le fichier `build/flasher_args.json` indique les adresses de l’image autonome. Un appareil déjà équipé d’un lanceur ou d’un firmware doit être vérifié avant de modifier sa table de partitions.

## Sources

- `hi8561_driver.*` et les paramètres du panneau proviennent de [Meck-P4 au commit 6034ffa](https://github.com/pelgraine/Meck-P4/tree/6034ffa69de65f69433ae380f08d7cd0ae122f02/components/private_library). Les notices sont conservées.
- Le cortex, le rendu et le World Model reprennent les bases de [Muse‑Spyke‑Orbe au commit 8db3a1a](https://github.com/gat45/muse-spyke-orbe/tree/8db3a1a11bf06d1b8288e1f367f760709ffc0a4b/firmware).
