# ORBE — modules C testés : encodeur BPE, Engram P4, minGRU int8 (18 décembre 2026)

Modules ajoutés au firmware, vérifiés sur hôte contre les références Python
et, pour l'ensemble, exécutés dans ESP-EMU 1.6.0. Aucune carte P4 physique :
rien n'est mesuré sur silicium.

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
  `transformer_step.c`. Commande : `python train_engram_p4.py` depuis `lang-fr`
  (300 récits d'apprentissage, 4 époques, lots de 32, lr 1e-3, seed 0, 198,3 s
  sur hôte). Journal : [train_engram_p4.log](train_engram_p4.log).
- Bits/token (log2) sur les 1046 chunks de test : **4,87213 sans Engram →
  4,83854 avec Engram** (-0,0336 b/tok) après entraînement. Avant entraînement
  l'Engram initial donne 4,87213 (contribution nulle à l'arrondi près).
- `main/orbe_engram.c/.h` + `orbe_engram_q8.h` (généré par
  `gen_engram_header.py` depuis `lang-fr/artifacts/engram_p4.npz`, local et
  ignoré par Git ; en-tête versionné, 1 419 428 octets). Q8 par tenseur.
- Branchement : option de build `ORBE_ENGRAM` (désactivée par défaut pour
  conserver la référence Q8 non modifiée). Dans `transformer_step.c`, appel
  `orbe_engram_step(tok, x)` après les 3 couches et avant la LayerNorm finale ;
  `transformer_reset()` remet l'historique Engram à zéro. Diagnostic `main.c` :
  `engram: d=96 vocab=1024`.
- Effet présent mais discret : sur la séquence gloutonne du prompt, l'écart
  max de logits entre modèle de base et modèle + Engram est 0,639 ; les tokens
  gloutons sont inchangés (431, 354 en fin de séquence).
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
- Option `-DORBE_MINGRU=1` : `main.c` exécute les deux chemins (3 tokens du
  prompt + 8 gloutons) et journalise temps émulé et écart de logits.
- Isolation CPU hôte (`test_orbe_mingru_c.py`) : chemin flottant conforme à
  Python (écart logits < 5e-3, même argmax) ; chemin int8 même argmax final,
  écart logits < 0,25 (seuil du test).

## 4. Build `emu_tts_i2s` avec les nouveaux modules et essai ESP-EMU

Build ESP-IDF 5.5, cible `esp32p4`, rev < 3.0 (`sdkconfig.emu`), options
`ORBE_AGENT_TOOLS=1 ORBE_TTS=1 ORBE_TTS_I2S=1 ORBE_MINGRU=1 ORBE_ENGRAM=1`
(sources : `main/CMakeLists.txt`). Journal :
[build_emu_tts_i2s.log](build_emu_tts_i2s.log).

- `lang_p4.bin` : **2 816 016 octets** (0x2af810), 73 % de la partition app de
  10 Mo libre. +751 456 o par rapport à l'ancien `emu_tts_i2s` (2 064 560 o,
  0x1f80b0) : tables Q8 Engram (412 Ko) + minGRU (331 Ko) + code.
- Aucun avertissement sur `orbe_engram.c`, `orbe_mingru.c`, `transformer_step.c`,
  `main.c` ou `orbe_bpe.c` (seuls deux avertissements Kconfig `LV_CONF_SKIP`
  déjà présents dans les défauts).
- Image virtuelle : `/e/P4-1217/emu-P4/orbe_i2s_engram_mingru_1218.virtual`,
  SHA-256 `e05923f4b35bca8e21b4503ec25681a8102f87bd59dabeb270e4095fec1c011b`.
- Essai ESP-EMU 1.6.0 (ROM P4 v1.0), journal complet :
  [emu_tts_i2s_engram_mingru.log](emu_tts_i2s_engram_mingru.log).
  - `bpe encode: ok`
  - `engram: d=96 vocab=1024` (Engram actif dans le Transformer)
  - `mingru float: ok tokens=11 us=174835 tok0=46 tok1=10 tok2=10`
  - `mingru int8: ok tokens=11 us=110309 same=1 maxd=0.011903 tok0=46 tok1=10 tok2=10`
  - `agent tools: free=33264992 reserve=131072 fit131072=1`
  - génération 16 tokens (`305,402,286,108,346,46,10,10,290,305,312,411,44,323,431,354`),
    comme avant le branchement Engram ; texte décodé
    `Le petit chat était très flée.`
  - `W orbe_audio: XL9535 not present; power rails unchanged`,
    `W orbe_audio: ES8311 init failed: ESP_ERR_INVALID_STATE` (codec absent
    de l'émulateur), puis
    `pcm ok: blocks=2192 samples=70144 ms=1220 peak=14266 mean_abs=1558 nonzero=49519`,
    `i2s out: off rejected=0`, `tts: ok`.
  - Aucune ligne `E (` dans le journal.

### Comparaison vitesse/parité minGRU (émulée, 11 pas)

| Chemin | Temps émulé | Tokens gloutons 3 premiers | Écart max logits vs flottant |
|---|---:|---|---:|
| flottant sur poids Q8 | 174 835 µs | 46, 10, 10 | référence |
| int8 + accumulate int32 | 110 309 µs | 46, 10, 10 (identiques) | 0,011903 |

Soit environ -36,9 % de temps émulé (×1,58) sur cette sonde de 11 pas. C'est
un temps ESP-EMU, pas une mesure sur silicium P4, et la sonde est courte :
l'écart n'est pas une garantie de gain sur carte.

## Vérifications exécutées

- Hôte : `python -m pytest -q tests/test_orbe_bpe.py tests/test_orbe_engram_c.py tests/test_orbe_mingru_c.py tests/test_orbe_text.py`
  → 9 tests passés ([host_tests_engram_mingru.log](host_tests_engram_mingru.log)).
  Les tests Engram et minGRU utilisent des artefacts locaux ignorés par Git
  (`engram_p4.npz`, `mingru224_seed63.npz`) et sont sautés s'ils sont absents.
- Build ESP-IDF et essai ESP-EMU ci-dessus.

## Non vérifié

- Pas de carte P4 : pas de son réel, pas de mesure de vitesse ni d'énergie
  sur silicium ; `us=174835` et `us=110309` sont des temps émulés.
- Le gain de vitesse int8 n'a été mesuré qu'en émulation, sur 11 pas ; pas de
  kernels PIE ni de QAT ajoutés.
- L'Engram est branché après les 3 couches du Transformer et avant la
  LayerNorm finale (pas dans l'attention ni dans les FFN internes). Le gain
  de qualité est mesuré sur le corpus de test en bits/token hôte, pas sur
  carte.
- `emu_tts_i2s` : chemin codec présent (XL9535/ES8311) toujours non exécuté
  (matériel absent de l'émulateur).
- Encodeur BPE : classement Unicode simplifié hors lettres latines/ponctuation
  courante ; validé sur le corpus français présent et 30 textes de test.
