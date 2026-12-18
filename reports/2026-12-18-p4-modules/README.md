# ORBE — modules C testés : encodeur BPE, Engram, minGRU borné (18 décembre 2026)

Trois modules ajoutés au firmware, vérifiés sur hôte contre les références
Python et, pour BPE et minGRU, exécutés dans ESP-EMU 1.6.0. Aucune carte
P4 physique : rien n'est mesuré sur silicium.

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

## 2. Engram en C (270 400 paramètres)

- `main/orbe_engram.c/.h` + `orbe_engram_q8.h` (généré par
  `gen_engram_header.py` depuis `lang-fr/artifacts/engram.npz`, Q8 par
  tenseur). Même calcul que `engram.engram_lookup` + `engram_gate` :
  `emb = table[hash(3 derniers tokens)]`, `gate = sigmoid(hidden @ gate_W +
  gate_b)`, `hidden += (gate * emb) @ proj` ; aucun effet avant le 3e token.
- Test hôte (`test_orbe_engram_c.py`) : 15 tokens, hidden 64 dims, écart max
  < 2e-4 à chaque pas contre Python avec les mêmes poids déquantifiés.
- **Non branché dans le firmware** : l'artefact `engram.npz` est celui du
  Transformer `artifacts/transformer.npz` (V512, d64, L2). Le Transformer
  P4 du firmware est V1024, d96, L3 : il faudrait un Engram réentraîné pour
  ce modèle, sinon les dimensions ne correspondent pas.

## 3. minGRU borné d224 (331 200 paramètres, V1024)

- `main/orbe_mingru.c/.h` + `orbe_mingru_q8.h` (généré par
  `gen_mingru_header.py`). Option de build `ORBE_MINGRU` (désactivée par
  défaut) : diagnostic `main.c` qui consomme 3 tokens du prompt puis génère
  8 tokens gloutons et chronomètre le tout.
- Poids : `lang-fr/precision_lab/train_mingru224.py` reproduit le bras
  `mingru224` de `p4_language_scale` (seed 63, d=224, V=1024, 256 pas,
  lr 0.002, lots de 8) : 331 200 paramètres, perte 6,9362 → 4,256 en 65 s
  sur hôte. L'artefact `lang-fr/artifacts/mingru224_seed63.npz` reste
  ignoré par Git ; l'en-tête Q8 généré est versionné.
- Test hôte (`test_orbe_mingru_c.py`) : prompt `[527,374,795]` + 6 tokens
  générés ; logits finaux à moins de 5e-3 de Python (poids Q8 déquantifiés),
  même argmax. Glouton Python : `[46, 10, 10, 10, 34, 67, 39, 433]`
  (« Le petit chat.\n\n\n"C'est »).
- Calcul en flottant sur poids Q8 (pas d'activations int8 + accumulate int32,
  pas de kernels PIE) : c'est une parité fonctionnelle, pas un gain de vitesse.

## Vérifications exécutées

- Hôte : `python -m pytest -q tests/test_orbe_bpe.py tests/test_orbe_engram_c.py tests/test_orbe_mingru_c.py`
  → 6 tests passés. Les tests utilisent des artefacts locaux ignorés par Git
  (`bpe_1024_full.json`, `engram.npz`, `mingru224_seed63.npz`) et sont
  sautés s'ils sont absents.
- Builds ESP-IDF 5.5, cible `esp32p4`, rev < 3.0 (`sdkconfig.emu`) :

| Build | Options | `lang_p4.bin` | SHA-256 image `.virtual` |
|---|---|---:|---|
| `build/emu_tts` | `ORBE_AGENT_TOOLS=1 ORBE_TTS=1` | 1 997 664 o (0x1e7b60) | `721568ee465c0a60baa75231c0898d126effdae3bcbce573716aebbef9c90174` |
| `build/emu_mingru` | `ORBE_AGENT_TOOLS=1 ORBE_MINGRU=1` | 906 240 o (0xdd400) | `713d6ac2f36cbfbb59d2fe29d059dee1424109cdaea6c703a227dbbe2d4a03e0` |

  `emu_tts` : +4 336 o par rapport au build `emu_tts` précédent
  (1 993 328 o, 0x1e6a70). `emu_mingru` : 906 240 o, 91 % de la partition
  app de 10 Mio encore libre. Aucun avertissement sur `orbe_bpe.c`, `orbe_mingru.c` ni
  `main.c`. Le build `emu_tts_i2s` (codec ES8311) n'a pas été refait.

- Émulation ESP-EMU 1.6.0 (ROM P4 v1.0), journaux dans ce dossier :
  - [emu_bpe.log](emu_bpe.log) (`emu_tts`) : `bpe encode: ok`, puis
    `pcm ok: ... samples=70144 ms=1240 peak=14266`, `tts: ok`, aucune ligne `E (`.
  - [emu_mingru.log](emu_mingru.log) (`emu_mingru`) : `bpe encode: ok`,
    `mingru: ok tokens=11 us=174794 tok0=46 tok1=10 tok2=10` (les 3 premiers
    tokens correspondent au glouton Python), puis la génération Q8 habituelle
    du Transformer.

## Non vérifié

- Pas de carte P4 : pas de son réel, pas de mesure de vitesse ni d'énergie
  sur silicium ; `us=174794` pour 11 tokens (~15,9 ms/token) est un temps
  émulé, pas une mesure P4.
- Engram non branché dans le Transformer P4 (dimensions différentes).
- minGRU : pas d'activations int8 + accumulate int32 ni de kernels PIE ;
  pas de QAT ni de évaluation de qualité ajoutée ici.
- Encodeur BPE : classement Unicode simplifié hors lettres latines/ponctuation
  courante ; validé sur le corpus français présent et 30 textes de test.
