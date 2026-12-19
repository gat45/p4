# Transformer embarqué P4 (diagnostic tokenisé)

Cible ESP32-P4, PSRAM et flash. Le code est un runtime Transformer causal, pas un assistant vocal complet. Poids Q8 réels inclus dans main/transformer_q8.h. Les vecteurs main/transformer_vectors.h contiennent une référence Python Q8.
- 327 840 paramètres, vocabulaire 1024, d=96, 3 couches, contexte 64.
- État singleton à propriétaire unique, allocation PSRAM à l'initialisation (151 556 octets avec logits sur hôte). Poids constants; vérifier leur placement par la carte des sections du build IDF.
- Garde de ressources avant chaque token, reset en cas d'interruption, entrées et capacité contrôlées. La garde ne réserve pas de temps CPU et ne garantit pas les échéances audio.
- API int IDs; `orbe_text.c` décode les IDs en UTF-8 avec la table BPE 1024 (`orbe_tokens.h`). `orbe_bpe.c` encode le texte UTF-8 dans l'autre sens (mêmes fusions que `lang-fr/bpe.py`, table `orbe_bpe_merges.h` générée par `gen_bpe_header.py`). Diagnostic firmware : `bpe encode: ok` pour "Le petit chat" → [527,374,795]. Test hôte : `tests/test_orbe_bpe.py`. Aucun SNN/radio/outil branché dans cette démo.
- **TTS français optionnel** : `-DORBE_TTS=1` ajoute `orbe_tts.c` et le composant local `components/picotts` (PicoTTS fr-FR, Apache-2.0). Le diagnostic décode le prompt + les 16 tokens, synthétise une fois en PCM 16 kHz et vérifie le signal sans haut-parleur (pas d'I2S). Ressources 1 215 172 o en flash, 1,1 Mo de tas PSRAM. Preuve émulateur : `reports/2026-12-18-p4-tts/` (70 144 échantillons = 4,384 s de PCM, pas une mesure silicium). Test hôte : `tests/test_orbe_text.py`. SNN/MoE/PLE/JEPA restent hors firmware ; l'Engram P4 est optionnel (`-DORBE_ENGRAM=1`).
- **Sortie haut-parleur optionnelle** : `-DORBE_TTS_I2S=1` (avec `-DORBE_TTS=1`) ajoute `orbe_audio_out.c` : I2S maître 16 kHz stéréo 16 bits + codec ES8311 (esclave, MCLK 256×) + alim 5 V via XL9535, broches LilyGO T-Display P4 (MCLK 13, BCLK 12, WS 9, DOUT 10, I2C 20/21, XL9535 7/8). Séquence de registres ES8311 reprise de `espressif/esp_codec_dev` (Apache-2.0). Testé dans ESP-EMU contre la carte co-simulée `emu/cosim_orbe_board.py` (XL9535/ES8311/I2S WAV) : `XL9535 power enabled`, `ES8311 ready: 16000 Hz`, `i2s out: on rejected=0`, WAV 25 s. Repli sans codec : avertissements, `i2s out: off`, PicoTTS continue. Pas testé sur carte réelle.
- **Console UART optionnelle** : l'ESP32-P4 démarre par un tour auto « Le petit chat » puis écoute l'UART 115200 (`prompt>`). Commandes : `<texte>` (prompt libre, conversation conservée dans 64 tokens avec reset automatique si plein), `/reset`, `/sample <temp> <topk> <texte>`, `/mingru <texte>` (minGRU int8 + TTS), `/tools`, `/help`. Le TTS découpe et synthétise phrase par phrase pendant la génération. Détails et journaux : `reports/2026-12-18-emu-features/`.
- Q8 par défaut. Ternaire (2 bits stockés, 3 valeurs), INT3 et INT4 sélectionnables via en-têtes générés.
- **Test emule** (ESP-EMU 1.6.0, ROM P4 v1.0) : boot OK, 32 Mo PSRAM, outils
  executes (`fit131072=1`), generation 16 tokens (env. 29 ms/token en temps
  emule). Voir `reports/2026-12-18-emulator/`. Build emu : `sdkconfig.emu`
  (rev < 3.0) et `assemble_virtual.py`.
- Build ESP-IDF 5.5 verifie le 18/12/2026 pour `esp32p4` : `idf.py build` OK,
  `lang_p4.bin` 570 288 octets, image totale 569 914 octets. `sdkconfig.defaults`
  ajoute `CONFIG_BOOTLOADER_FLASH_DC_AWARE=y` requis pour le flash 120 MHz.
  Aucune carte P4 connectee (COM4/COM6 sont des ESP32-S3) : pas de flash.
- `ngram_safe.c` / `ngram_lookup.c` : table N-gram triee et melange de logits
  (test hote C OK, aucune table binaire flashee par defaut).
- `agent_tools.c` : registre d'outils en lecture seule (3 outils, 4 appels max, validation avant exécution, sans allocation). Diagnostic optionnel `-DORBE_AGENT_TOOLS=1` dans `main.c` ; test hôte C dans `lang-fr/tests/test_agent_tools_c.py`. Aucun I/O, aucun réseau, pas d'appel par le modèle P4.
- `orbe_engram.c/.h` : Engram P4 réentraîné pour le Transformer du firmware (V1024, d96, L3) à partir de `transformer_q8.h` : table 4096 × 96, gate 96 × 96, proj 96 × 96, n-gram 3, vocab 1024, 411 744 paramètres, poids Q8 dans `orbe_engram_q8.h` généré par `gen_engram_header.py` depuis `lang-fr/artifacts/engram_p4.npz` (artefact local ignoré, reproduction : `python train_engram_p4.py --stories 900 --epochs 8 --batch 64` depuis `lang-fr`). Mesure test : bits/token 4,87213 → 4,63795 (-0,23418) après 8 époques sur 900 récits. Option `-DORBE_ENGRAM=1` : `orbe_engram_step(tok, x)` est appelé dans `transformer_step.c` après les 3 couches et avant la LayerNorm finale ; `transformer_reset()` remet l'historique Engram à zéro. Diagnostic : `engram: d=96 vocab=1024`. Hôte : parité du module et du Transformer branché contre Python (`tests/test_orbe_engram_c.py`), écart logits < 5e-3 sur 9 tokens.
- `orbe_mingru.c/.h` : minGRU borné d224, 331 200 paramètres, V1024, poids Q8 dans `orbe_mingru_q8.h` généré par `gen_mingru_header.py` depuis `lang-fr/artifacts/mingru224_seed63.npz` (produit par `python -m precision_lab.train_mingru224`). Deux chemins : flottant sur poids Q8 (défaut) et activations int8 + accumulate int32 (`orbe_mingru_set_int8(1)`). Option `-DORBE_MINGRU=1` : diagnostic `main.c` qui exécute les deux chemins sur 64 pas (3 tokens du prompt + 61 gloutons) et journalise temps émulé, tokens et écart de logits. Hôte : parité contre Python et seuil int8/flottant dans `tests/test_orbe_mingru_c.py`. Pas de kernels PIE. Détails : `reports/2026-12-18-p4-modules/`.

## Construire (à valider sur carte)
```sh
idf.py set-target esp32p4
idf.py build
# Option format bas bits, chemin absolu généré par quant_transformer.py
idf.py -DORBE_QUANT_HEADER=/chemin/absolu/INT3.h build
# Variante avec TTS français et diagnostic outils (build émulé rev 1.0)
idf.py -B build/emu_tts -D SDKCONFIG=build/emu_tts/sdkconfig \
  -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" \
  -D ORBE_AGENT_TOOLS=1 -D ORBE_TTS=1 build
# Variante TTS + sortie I2S/ES8311 (carte LilyGO T-Display P4 ; compile seulement)
idf.py -B build/emu_tts_i2s -D SDKCONFIG=build/emu_tts_i2s/sdkconfig \
  -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" \
  -D ORBE_AGENT_TOOLS=1 -D ORBE_TTS=1 -D ORBE_TTS_I2S=1 build
# Variante minGRU borné d224 (diagnostic, 331 200 paramètres Q8)
idf.py -B build/emu_mingru -D SDKCONFIG=build/emu_mingru/sdkconfig \
  -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" \
  -D ORBE_AGENT_TOOLS=1 -D ORBE_MINGRU=1 build
# Variante Engram P4 branché dans le Transformer (411 744 paramètres Q8)
idf.py -B build/emu_engram -D SDKCONFIG=build/emu_engram/sdkconfig \
  -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" \
  -D ORBE_AGENT_TOOLS=1 -D ORBE_ENGRAM=1 build
# Variante complète émulée : TTS + I2S + minGRU + Engram
idf.py -B build/emu_tts_i2s -D SDKCONFIG=build/emu_tts_i2s/sdkconfig \
  -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" \
  -D ORBE_AGENT_TOOLS=1 -D ORBE_TTS=1 -D ORBE_TTS_I2S=1 \
  -D ORBE_MINGRU=1 -D ORBE_ENGRAM=1 build
# Carte co-simulée ESP-EMU (XL9535 + ES8311 + I2S WAV) : voir emu/cosim_orbe_board.py
#   bash emu/run_emu_cosim.sh <firmware.virtual> <prefixe_sortie>
```
Le build IDF et la mesure d'énergie/débit P4 nécessitent la cible; ne pas assimiler aux tests hôte.
## Compatibilité Recovery (P4)
- Orbe est accepté comme firmware invité par le Recovery P4 après ajout de son image au catalogue (`firmware/p4-recovery/main/storage.hpp`).
- Image de référence : `dist/orbe_voice_p4_2026-12-18/lang_p4.bin`, 2 853 568 octets, digest `7dd860568b92a68cf93714113dbcfe5ef76602ea5b52e9b6246c48bf3cc9d0ca`.
- Build pour Recovery : utiliser `partitions-recovery.csv` (table live) au lieu de `partitions.csv` :
  `idf.py -B build/orbe_recovery -D SDKCONFIG=build/orbe_recovery/sdkconfig -D SDKCONFIG_DEFAULTS="sdkconfig.defaults;sdkconfig.emu" -D PARTITION_TABLE_CSV_PATH=partitions-recovery.csv -D ORBE_AGENT_TOOLS=1 -D ORBE_TTS=1 -D ORBE_TTS_I2S=1 -D ORBE_MINGRU=1 -D ORBE_ENGRAM=1 build`
  (l'application est installée par le Recovery dans `meshtastic` à `0x780000`).
- Le binaire Orbe ne doit pas être flashé à `0x0` ni écraser `factory` (Recovery).

## Reproduire sur hôte
Depuis lang-fr, exécuter `python quant_transformer.py --out /tmp/quant_p4` (NumPy et cc). Le banc reconstruit le BPE sur le corpus vérifié, teste le split de 100 récits et vérifie la parité C/Python de quatre variantes. Voir reports/2026-12-18/README.md. Les poids FP32 d'origine ne sont pas inclus; la requantification part du Q8. Le tokenizer original n'est pas archivé, la reconstruction est contrôlée par le prompt et le résultat Q8 de référence.
