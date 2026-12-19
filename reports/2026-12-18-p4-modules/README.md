# ORBE — modules C testés : encodeur BPE, Engram P4, minGRU int8 (18 décembre 2026)

Modules ajoutés au firmware, vérifiés sur hôte contre les références Python
et exécutés dans ESP-EMU 1.6.0. Aucune carte P4 physique : rien n'est mesuré
sur silicium.

## 1. Encodeur BPE 1024 (texte UTF-8 → IDs)

- `firmware/orbe-llm/main/orbe_bpe.c/.h` : même découpage ` ?\w+| ?[^\w\s]+|\s`
  et mêmes 768 fusions que `lang-fr/bpe.py:encode`. Limite documentée :
  points de code Unicode classés comme lettres latines courantes / ponctuation
  usuelle, pas une table Unicode complète.
- `orbe_bpe_merges.h` généré par `gen_bpe_header.py` depuis
  `lang-fr/artifacts/bpe_1024_full.json`.
- Diagnostic firmware : encode `"Le petit chat"` et vérifie `[527, 374, 795]`,
  journal `bpe encode: ok`.
- Test hôte (`lang-fr/tests/test_orbe_bpe.py`) : 30 textes (18 cas construits
  avec accents, ponctuation, guillemets, espaces multiples, saut de ligne,
  mot de 300 octets ; 12 extraits de récits) identiques à `bpe.encode`, plus
  les refus de capacité / pointeurs nuls.

## 2. Engram P4 réentraîné et branché dans le Transformer (411 744 paramètres)

- `lang-fr/train_engram_p4.py` relit `firmware/orbe-llm/main/transformer_q8.h`
  (V1024, d96, L3, contexte 64) et déquantifie le Q8 par ligne comme le runtime
  C. Contrôle : déquantification fidèle (prompt « Le petit chat » → 305).
- Le Transformer reste figé. L'Engram (table 4096 × 96, gate 96 × 96,
  gate_b 96, proj 96 × 96, n-gram 3, vocab 1024) est entraîné par gradient
  analytique de la cross-entropy à travers la LayerNorm finale et la tête liée,
  avec le résidu `x += (gate(x) * emb) @ proj` appliqué au hidden avant la
  LayerNorm finale. Ordre et formules identiques à `orbe_engram.c` et
  `transformer_step.c`.
- Entraînement final : `python train_engram_p4.py --stories 900 --epochs 8
  --batch 64 --lr 1e-3 --seed 0` depuis `lang-fr` (tous les récits
  d'apprentissage, 305 480 tokens, 4 773 chunks, 1 960,1 s sur hôte). Journal :
  [train_engram_p4_900.log](train_engram_p4_900.log). Perte moyenne par époque :
  3,1774 → 2,8780. L'ancien essai 300 récits / 4 époques (4,83854 b/tok) est
  dans [train_engram_p4.log](train_engram_p4.log).
- Bits/token (log2) sur les 1 046 chunks de test : **4,87213 sans Engram →
  4,63795 avec Engram** (-0,23418 b/tok, ~4,8 %) après entraînement. Avant
  entraînement, l'Engram initial donne 4,87213 (contribution nulle à
  l'arrondi près).
- `main/orbe_engram.c/.h` + `orbe_engram_q8.h` (généré par
  `gen_engram_header.py` depuis `lang-fr/artifacts/engram_p4.npz`, local et
  ignoré par Git ; en-tête versionné, 1 426 145 octets). Q8 par tenseur.
- Branchement : option de build `ORBE_ENGRAM` (désactivée par défaut pour
  conserver la référence Q8 non modifiée). Dans `transformer_step.c`, appel
  `orbe_engram_step(tok, x)` après les 3 couches et avant la LayerNorm finale ;
  `transformer_reset()` remet l'historique Engram à zéro. Diagnostic `main.c` :
  `engram: d=96 vocab=1024`.
- Effet visible dans l'émulateur : la génération gloutonne du prompt devient
  `305,402,286,927,749,258,46,10,10,290,305,312,411,44,323,431` au lieu de
  `305,402,286,108,346,46,10,10,290,305,312,411,44,323,431,354` sans Engram ;
  le texte décodé devient `Le petit chat était très fatigué.` au lieu de
  `Le petit chat était très flée.`
- Tests hôte (`test_orbe_engram_c.py`) : en-tête à jour ; parité pas à pas du
  module C contre Python avec poids Q8 déquantifiés (15 tokens, hidden 96,
  écart max < 2e-4) ; parité du Transformer C branché (`-DORBE_ENGRAM=1`)
  contre Python sur 9 tokens (même argmax à chaque pas, écart max de logits
  < 5e-3).

## 3. minGRU borné d224 (331 200 paramètres, V1024), chemins flottant et int8

- `main/orbe_mingru.c/.h` + `orbe_mingru_q8.h` (généré par
  `gen_mingru_header.py`). Poids reproduits par
  `lang-fr/precision_lab/train_mingru224.py` (seed 63, 256 pas, lr 0,002,
  lots 8) : perte 6,9362 → 4,256 en 65 s ; artefact local ignoré par Git.
- Chemin flottant (défaut) inchangé. Nouveau chemin int8 + accumulate int32
  (`orbe_mingru_set_int8(1)`) : `x` (déjà int8 dans la table E) × Wz/Wc et
  `h` quantifié int8 par vecteur × E en produits int8→int32 exacts, puis
  remise à l'échelle en flottant. Les portes sigmoid/tanh et l'état h restent
  flottants.
- Option `-DORBE_MINGRU=1` : `main.c` exécute les deux chemins sur **64 pas**
  (3 tokens du prompt + 61 gloutons) et journalise temps émulé, égalité des
  tokens et écart max de logits.
- Isolation CPU hôte (`test_orbe_mingru_c.py`) : chemin flottant conforme à
  Python (écart logits < 5e-3, même argmax) ; chemin int8 même argmax final,
  écart logits < 0,25 (seuil du test, mesuré sur la sonde courte).

## 4. Builds et essais ESP-EMU

Builds ESP-IDF 5.5, cible `esp32p4`, rev < 3.0 (`sdkconfig.emu`).
Aucun avertissement sur nos fichiers (seuls deux avertissements Kconfig
`LV_CONF_SKIP` déjà présents dans les défauts).

### 4.1 Build `emu_engram` (Engram activé, sans TTS)

- Options : `ORBE_AGENT_TOOLS=1 ORBE_ENGRAM=1`. Journal :
  [build_emu_engram.log](build_emu_engram.log).
- `lang_p4.bin` : **985 312 octets** (0xf08e0). Image virtuelle :
  `/e/P4-1217/emu-P4/orbe_engram_1218b.virtual`, SHA-256
  `aa62ac64e56d0d165aa02403430bb925c7883b115c085c6e5e1a3b38f945ff01`.
- Essai ESP-EMU 1.6.0, journal [emu_engram.log](emu_engram.log) :
  `bpe encode: ok`, `engram: d=96 vocab=1024`,
  `agent tools: free=33264992 reserve=131072 fit131072=1`, 16 tokens générés
  (séquence avec Engram ci-dessus), puis génération suivante identique.
  Aucune ligne `E (`.

### 4.2 Build `emu_tts_i2s` (TTS + I2S + minGRU + Engram + console UART)

- Options : `ORBE_AGENT_TOOLS=1 ORBE_TTS=1 ORBE_TTS_I2S=1 ORBE_MINGRU=1
  ORBE_ENGRAM=1`. Journal : [build_emu_tts_i2s.log](build_emu_tts_i2s.log).
- `lang_p4.bin` : **2 853 568 octets** (0x2b8ac0), 73 % de la partition app de
  10 Mo libre. Image virtuelle : `/e/P4-1217/emu-P4/orbe_features_1218d.virtual`,
  SHA-256 `f63789ddd765bf174482af8435589a684f98a1159d62eefcd8002a02a3c7aacc`.
- Essai ESP-EMU 1.6.0 avec carte co-simulée XL9535 + ES8311 + I2S : détail et
  journaux dans `reports/2026-12-18-emu-features/`. Console UART : prompt
  libre, multi-tours (contexte 64), `/sample`, `/mingru`, `/tools`, `/help`,
  `/reset` ; phrases découpées et synthétisées pendant la génération.
  Co-sim : `XL9535 power enabled (5V on)`, `ES8311 ready: 16000 Hz, 16 bits,
  stereo, i2c=0x18`, 9× `i2s out: on rejected=0`, WAV 25,4 s (pic 16 391).
  Repli sans codec : avertissements XL9535/ES8311, PicoTTS OK, `i2s out: off`.
- Essai antérieur sans co-sim (codec absent de l'émulateur) :
  [emu_tts_i2s_engram_mingru.log](emu_tts_i2s_engram_mingru.log) :
  - `bpe encode: ok`
  - `engram: d=96 vocab=1024`
  - `mingru float: ok steps=64 us=1017774 tok0=46 tok1=10 tok2=10`
  - `mingru int8: ok steps=64 us=642357 same=1 maxd=0.015236 tok0=46 tok1=10 tok2=10`
  - `agent tools: free=33264992 reserve=131072 fit131072=1`
  - génération 16 tokens avec Engram (`305,402,286,927,749,258,46,10,10,290,305,312,411,44,323,431`),
    texte décodé `Le petit chat était très fatigué.`
  - `W orbe_audio: XL9535 not present; power rails unchanged`,
    `W orbe_audio: ES8311 init failed: ESP_ERR_INVALID_STATE` (codec absent
    de l'émulateur), puis
    `pcm ok: blocks=2174 samples=69568 ms=1200 peak=13644 mean_abs=1442 nonzero=45429`,
    `i2s out: off rejected=0`, `tts: ok`.
  - Aucune ligne `E (` dans le journal.

### Comparaison vitesse/parité minGRU (64 pas, émulation)

| Chemin | Temps émulé | Tokens gloutons 61 | Écart max logits vs flottant |
|---|---:|---|---:|
| flottant sur poids Q8 | 1 017 774 µs | identiques | référence |
| int8 + accumulate int32 | 642 357 µs | identiques (`same=1`) | 0,015236 |

Soit environ -36,9 % de temps émulé (×1,58) sur 64 pas (la sonde 11 pas
précédente donnait le même ordre : 174 835 → 110 309 µs, -36,9 %). C'est un
temps ESP-EMU, pas une mesure sur silicium P4.

## Vérifications exécutées

- Hôte : `python -m pytest -q tests/test_orbe_bpe.py tests/test_orbe_engram_c.py tests/test_orbe_mingru_c.py tests/test_orbe_text.py`
  → 9 tests passés ([host_tests_engram_mingru.log](host_tests_engram_mingru.log)).
  Les tests Engram et minGRU utilisent des artefacts locaux ignorés par Git
  (`engram_p4.npz`, `mingru224_seed63.npz`) et sont sautés s'ils sont absents.
- Suite hôte `tests/host/run.sh` : référence Q8 sans Engram 26/26, `maxerr
  3,34e-06`, syntaxe hôte OK (le build par défaut n'active pas `ORBE_ENGRAM`).
- Builds ESP-IDF et essais ESP-EMU ci-dessus.

## Non vérifié

- Pas de carte P4 : pas de son réel, pas de mesure de vitesse ni d'énergie
  sur silicium ; les temps `us` sont des temps émulés.
- Le gain de vitesse int8 n'a été mesuré qu'en émulation (64 pas) ; pas de
  kernels PIE ni de QAT ajoutés.
- L'Engram est branché après les 3 couches du Transformer et avant la
  LayerNorm finale (pas dans l'attention ni dans les FFN internes). Le gain
  de qualité est mesuré sur le corpus de test en bits/token hôte, pas sur
  carte.
- `emu_tts_i2s` : chemin codec XL9535/ES8311 et I2S exécuté seulement contre
  la carte co-simulée ESP-EMU ; toujours pas d'audio ni de registres sur
  silicium réel.
- Encodeur BPE : classement Unicode simplifié hors lettres latines/ponctuation
  courante ; validé sur le corpus français présent et 30 textes de test.
