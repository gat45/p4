# ORBE — PicoTTS français branché sur la sortie du Transformer (18 décembre 2026)

But : passer du diagnostic « IDs de tokens » à une voix française locale sur
ESP32-P4 rev 1.0. Le texte généré par le Transformer Q8 est maintenant décodé
en UTF-8 puis synthétisé par PicoTTS fr-FR. Preuve : exécution dans ESP-EMU
1.6.0, sans carte physique. Journal complet :
[emu_tts.log](emu_tts.log).

## Ce qui a été ajouté au firmware

- `main/orbe_text.c/.h` et `main/orbe_tokens.h` (généré par
  `firmware/orbe-llm/gen_token_table.py`) : décodage des 1024 tokens du
  tokenizer BPE en UTF-8. C'est une table de correspondance, pas un encodeur
  BPE. Elle vient de `lang-fr/artifacts/bpe_1024_full.json` (tokenizer
  reconstruit qui produit le prompt de référence « Le petit chat »).
- `main/orbe_tts.c/.h` : appel PicoTTS, comptage des échantillons PCM 16 kHz
  et heure de sortie. Option de build `ORBE_TTS` (désactivée par défaut).
- `components/picotts/` : composant local DiUS `esp-picotts` (Apache-2.0,
  moteur SVOX), ressources françaises seulement (`fr-FR_ta.bin` 381 936 o +
  `fr-FR_nk0_sg.bin` 833 236 o = 1 215 172 o) lues depuis le flash de
  l'application. Le moteur alloue 1 100 000 o en PSRAM à l'initialisation.
- `main/main.c` : une seule fois, décode `prompt + 16 tokens générés`, affiche
  `text: ...`, initialise PicoTTS, synthétise, arrête PicoTTS puis relâche la
  mémoire. `sdkconfig.defaults` fixe la langue française et le mode « ressources
  intégrées à l'application ».

Le reste du projet entraîné n'est pas remplacé : le firmware exécute toujours
le Transformer Q8 (327 840 paramètres). Engram, SNN, MoE, PLE et JEPA restent
des prototypes hôtes (`lang-fr/`) et ne sont pas branchés ici.

## Build

- ESP-IDF 5.5, cible `esp32p4`, répertoire `build/emu_tts`, options
  `sdkconfig.defaults` + `sdkconfig.emu` (rev < 3.0), `-DORBE_AGENT_TOOLS=1
  -DORBE_TTS=1`.
- `lang_p4.bin` : 1 991 280 octets (0x1e6a70), 81 % de la partition app de
  10 Mo encore libre. Image virtuelle 16 Mio assemblée par
  `assemble_virtual.py` : SHA-256 `87e6129855fe82c71d343406d17012001a27ff6ab832f51e7ee8c80c638b925f`.

## Résultat observé dans l'émulateur

Commande : `esp-emu --chip esp32p4 --rom esp32p4_rev0_rom.elf --efuse
rev1.virtual.efuse --psram-size 32M --net user --firmware orbe_tts_1218.virtual
--timeout 25s`.

- Boot : `chip revision: v1.0`, 32 Mo de PSRAM.
- Diagnostic outils : `agent tools: free=33264992 reserve=131072 fit131072=1`.
- Inférence à 923 ms (temps émulé) : 16 tokens, identiques au run précédent.
- Texte décodé affiché : `Le petit chat était très flée.\n\nIl était une fois, il y avait`.
  La qualité linguistique est celle du modèle, pas celle du TTS.
- PicoTTS charge le TA à `0x400adf70` et le SG à `0x4010b364`, démarre sa tâche.
- Synthèse à 2 163 ms : `pcm ok: blocks=2192 samples=70144 ms=1240 peak=14266
  mean_abs=1558 nonzero=49519`.
  - 70 144 échantillons à 16 kHz = **4,384 s de PCM**.
  - 49 519 échantillons non nuls sur 70 144 (70,6 %), crête 14 266 / 32 767.
  - 1 240 ms de temps émulé pour la synthèse ; **ce n'est pas une mesure sur
    silicium P4**.
- `lang_main: tts: ok` à 2 263 ms ; la génération suivante tourne à 7 723 ms.
  Aucune erreur `E (...)` dans le journal.

## Ce que ce test ne démontre pas

- Pas de son réel : aucun I2S/ES8311 branché, le PCM est compté puis jeté.
- Pas de carte P4 : le temps de synthèse est émulé.
- Pas de STT : le texte entre par le prompt fixe du Transformer ; Kroko-FR
  exige toujours une carte P4X rev 3 et ESP-IDF 6.1.
- Pas de mesure RAM exacte au-delà du log : PicoTTS annonce 1,1 Mo de tas
  PSRAM, libéré après la synthèse.
- Pas de BPE encodeur ni de pont Engram/SNN dans le firmware.

## Reproduire

```sh
# hôte : tests du détokeniseur et de la table de tokens
cd lang-fr && python -m pytest -q tests/test_orbe_text.py
# build émulé (depuis firmware/orbe-llm)
idf.py -B build/emu_tts -D SDKCONFIG=build/emu_tts/sdkconfig \
  -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" \
  -D ORBE_AGENT_TOOLS=1 -D ORBE_TTS=1 build
python firmware/orbe-llm/assemble_virtual.py firmware/orbe-llm/build/emu_tts /tmp/orbe_tts.virtual
```
