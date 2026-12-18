# Voix française locale sur ESP32-P4 : Kroko-FR, PicoTTS et fusion avec ORBE (18 décembre 2026)

Vérification des pistes `esp32-pie-asr` (Kroko-FR) et PicoTTS français,
et budget mémoire avec le modèle ORBE Fusion.

## Verdict

- **Kroko-FR (26,66 Mo) est le meilleur STT français embarqué sur P4X**, mais
  il **ne tourne pas sur la LilyGO T-Display P4 rev 1.0 du projet** : il exige
  un ESP32-P4 rev v3 (ESP32-P4X, 2 × 400 MHz, PIE 2.2) et ESP-IDF 6.1.
  L'émulateur local ne sert que la révision v1.0.
- **PicoTTS français passe sur la rev 1.0** : code ~175 Ko, ressources
  françaises 1,22 Mo en flash mappée, 1,1 Mo de RAM. C'est le TTS local
  immédiatement compatible, mais la voix est synthétique (formants).
- **« Fusion » = pipeline dans le même firmware**, pas fusion de poids :
  Kroko-FR (audio → texte) → ORBE (texte → texte) → PicoTTS (texte → audio).
  Les architectures, vocabulaires et formats sont différents.

## 1. Kroko-FR / esp32-pie-asr : faits vérifiés

Sources : README GitHub `BoumedineBillal/esp32-pie-asr` (v1.2, 11/12/2026),
carte HF `BoumedineBillal/esp32-pie-asr-kroko-fr`, `docs/design.md`.

| Point | Valeur |
|---|---|
| Modèle | Kroko-FR, transducteur Zipformer2 en streaming |
| Paramètres | 65,7 M |
| Fichier poids | `kroko-fr-q24-v1.bin`, 26 657 152 octets (format KRK1) |
| Quantification | 2 et 4 bits, groupes de 128 |
| WER FLEURS français | 13,11 % (beam 4) ; Kroko int8 13,02 % |
| WER MLS français (PC) | 8,44 % (beam 4), 8,59 % (greedy) |
| Licence poids | CC-BY-SA 4.0 (Kroko/Banafo) |
| Licence code | Apache-2.0 |
| Matériel exigé | ESP32-P4 rev v3 (P4X), 32 Mo PSRAM |
| Outils | ESP-IDF 6.1 |
| Vitesse P4X | anglais : 0,90 s pour 1,28 s d'audio (0,70× temps réel) ; français non publié |
| Chargement SD | poids lus de la microSD vers la PSRAM au boot (2,9 s en anglais) |

### Budget PSRAM sur P4X (32 Mo)

D'après `docs/design.md` : poids 26,65 Mo + état/mémoire de travail ~4 Mo +
framebuffer écran 1,2 Mo (1024×600) = il reste **~0,5 Mo** au minimum en
écoute. Sans grand écran, il reste ~1,7 Mo.

Ajouts ORBE : modèle Fusion Q8 ~0,42 Mo ; PicoTTS 1,1 Mo = **1,52 Mo**.
- Avec l'écran 1024×600 de la carte P4X Function-EV utilisée par
  `esp32-pie-asr` (ce n'est pas la LilyGO T-Display P4 rev 1.0) : ne rentre
  pas (~1 Mo de trop).
- Sans écran : très serré (~0,2 Mo de marge), à mesurer sur carte.

### Blocages pour le projet actuel

- La LilyGO T-Display P4 du projet est une **P4 rev 1.0** (flash 16 Mo),
  comme l'émulateur ESP-EMU (`esp32p4_rev0_rom.elf`, boot v1.0 à 360 MHz).
  `esp32-pie-asr` exige la rev v3 et son PIE 2.2 : l'image ne peut pas être
  testée ici. Porter les noyaux C de référence sur rev 1.0 est théoriquement
  possible mais non testé et beaucoup plus lent.
- ESP-IDF local : 5.5. `esp32-pie-asr` demande 6.1. Il faut installer IDF 6.1
  ou porter le moteur.
- Pour utiliser Kroko-FR, il faut donc une carte P4X (rev 3) avec 32 Mo de
  PSRAM, ou se limiter au serveur/hôte.

## 2. PicoTTS français

Sources : `DiUS/esp-picotts` (composant ESP-IDF `jmattsson/picotts` 1.1.4,
Apache-2.0), fichiers `pico/lang`.

| Point | Valeur |
|---|---|
| Code moteur | ~175 Ko de flash |
| Ressources françaises | `fr-FR_ta.bin` 381 936 o + `fr-FR_nk0_sg.bin` 833 236 o = **1 215 172 o** (flash mappée) |
| RAM à l'initialisation | **1,1 Mo** (`PICO_MEM_SIZE = 1 100 000`, alloué par `malloc`) |
| Sortie | PCM 16 bits, 16 kHz |
| Cible | indépendant du cœur ; recommandé avec PSRAM ; compatible rev 1.0 et IDF 5.5 |
| Qualité | voix de synthèse par formants, moins naturelle qu'un TTS neuronal |
| Licence | Apache-2.0 |

C'est le seul candidat STT/TTS qui s'intègre tout de suite au firmware ORBE
rev 1.0. Il manque encore le décodage texte d'ORBE : le firmware actuel ne
sort que des IDs de tokens, sans tokenizer ni détokeniseur.

## 3. Autres petits modèles vérifiés

| Modèle | Rôle | Taille | Licence | État |
|---|---|---|---|---|
| `Cornebidouil/moonshine-tiny-fr` | STT FR | 27,1 M ; 108,4 Mo fp32 ; ~14-16 Mo en 4 bits (estimé) | MIT (carte) | nécessite un moteur C et une quantification ; WER MLS-FR 21,8 % ; pas de port P4 |
| `DanielSuncost/tiny-voca-fr` | TTS FR | 4,5 M ; 18,2 Mo PyTorch / 21,4 Mo ONNX fp32 | Apache-2.0 | sortie 24 kHz, 2 voix ; nécessite `espeak-ng` et un runtime ONNX (absent du P4) ; quantification ~5 Mo à faire |
| sanoTTS français (`Ampixa/sanoTTS`, `sanotts_fr_orig`) | TTS FR neuronal | 1,57 M params ; ~2 Mo en int8 (estimé) ; runtime C int8 | projet GPL-3.0 (runtime MIT) | distillé de Piper `fr_FR-siwis-medium` ; BOARDS.md compile pour ESP32-P4 (vitesse mesurée seulement sur S3) ; bien plus petit que PicoTTS en RAM ; licence à vérifier pour le dépôt |
| Piper `fr_FR-siwis-low` | TTS FR | 28,1 Mo ONNX ; medium 63,2 Mo | CC-BY 4.0 (voix) | trop lourd brut pour 32 Mo avec ORBE |

Si la qualité PicoTTS déçoit, `tiny-voca-fr` est le meilleur candidat neural
à porter (quantifier en int8 ~5 Mo, remplacer `espeak-ng` par un G2P français
compact, cœur ONNX en C). Ce n'est pas du travail immédiat.

## 4. Fusion avec ORBE : architecture proposée

```
Micro I2S (ES8311)
        │
        ▼
STT : Kroko-FR (sur P4X) ou hôte/Moonshine            [poids 26,66 Mo en PSRAM ou hors carte]
        │ texte français
        ▼
ORBE : tokenizer BPE → modèle ORBE → texte            [0,21-0,43 Mo en PSRAM]
        │ réponse texte
        ▼
TTS : PicoTTS FR (flash mappée, 1,1 Mo RAM)            [ressources 1,22 Mo en flash]
        │ PCM 16 kHz
        ▼
I2S haut-parleur
```

Points d'intégration :
- **Pont texte** : Kroko-FR sort du texte avec un BPE de 650 tokens ; ORBE
  utilise son propre BPE (257/1024). On détokénise puis retokénise ; aucune
  fusion de poids n'est nécessaire ni réaliste.
- **Mémoire** : sur P4 rev 1.0, garder ORBE Fusion Q8 (~0,42 Mo) + PicoTTS
  (1,1 Mo) en PSRAM. Sans STT embarqué, il reste >30 Mo libres.
- **ORDRE** : si P4X un jour, charger Kroko au boot depuis la SD, lancer
  ORBE, et n'allouer PicoTTS qu'à la demande (ou accepter une marge PSRAM
  très faible). Préférer un boîtier sans écran pour la voix, ou un écran
  plus petit que 1024×600.
- **Audio** : le firmware actuel n'a ni I2S ni ES8311 ; c'est le prochain
  gros morceau d'intégration, indépendant du choix STT/TTS.

## 5. Décision conseillée

1. **Maintenant, sur rev 1.0** : intégrer PicoTTS français au firmware ORBE
   (ok IDF 5.5, 1,2 Mo flash, 1,1 Mo PSRAM), ajouter le détokeniseur ORBE et
   l'I2S/ES8311. Le STT reste sur l'hôte (Whisper déjà en place) ou attend
   une carte P4X.
2. **Si achat/utilisation d'une carte P4X** : reprendre `esp32-pie-asr` avec
   IDF 6.1 et `PIEASR_LANG=fr`, charger `kroko-fr-q24-v1.bin` depuis la SD.
   Prévoir le budget PSRAM ci-dessus : sans écran ou avec un petit écran.
3. **Si on reste sur rev 1.0 avec STT embarqué** : explorer un port C de
   Moonshine-tiny-fr quantifié 4 bits ; aucun résultat de vitesse P4 à ce
   jour, à mesurer avant promesse.

## 6. Évaluation du plan « trois niveaux » (ORBE multimodal)

### Niveau 1 — Cascade STT → ORBE → TTS : faisable maintenant

- C'est le seul niveau réalisable sans réentraînement et sans GPU.
- Sur la **LilyGO rev 1.0** : TTS PicoTTS ou sanoTTS français possible ;
  STT local Kroko-FR impossible (rev 3 / IDF 6.1 requis). Le STT reste sur
  l'hôte (Whisper déjà validé) ou sur une carte P4X.
- Il manque dans le firmware ORBE : le détokeniseur BPE (sortie actuelle =
  IDs de tokens), le driver I2S/ES8311 et le lien vers un agent texte.
- Le modèle ORBE Fusion permet de tenir dans 32 Mo de PSRAM avec PicoTTS
  (0,42 + 1,1 Mo) ; sanoTTS est encore plus léger en RAM (~2 Mo estimé) et
  sa voix française est probablement plus naturelle, mais son poids
  GPL-3.0 doit être accepté.

### Niveau 2 — Encodeur audio branché sur les embeddings ORBE : recherche

- Exige d'entraîner une projection audio → espace ORBE (d = 32/128 selon
  le modèle), un nouveau jeu de données audio-texte étiqueté, et un
  réentraînement partiel. Rien de cela n'existe aujourd'hui.
- Les briques SNN, MoE, PLE, Engram et JEPA existent surtout en **Python**
  (`orbe_fusion.py`, `engram.py`, `jepa.py`, etc.) ; le firmware
  `firmware/orbe-llm` contient le Transformer Q8, les N-grams et les outils,
  sans SNN ni audio. Il ne faut pas surestimer l'état du firmware.
- Injecter du PCM brut est exclu (le plan le dit déjà) ; même des tokens
  audio compressés ajoutent beaucoup d'étapes au contexte T=16/32/64.
- « Kroko-FR comme professeur acoustique » : séduisant, mais Kroko-FR est
  un transducteur ASR (texte), pas un simple encodeur ; il faudrait extraire
  ses états, entraîner un élève, et vérifier la licence CC-BY-SA 4.0 des
  poids et des sorties dérivées.
- Les kernels PIE de Kroko-FR sont pour la rev 3 : pas de réutilisation
  directe sur la rev 1.0.

### Niveau 3 — ORBE multimodal natif : pas maintenant

- Exige un corpus audio-texte français conséquent, un tokenizer audio
  discret ou continu, un entraînement multi-étapes sur GPU et une
  validation de qualité. Rien n'est mesurable sur la P4 seule.
- Vouloir fusionner les poids de Kroko-FR, ORBE et PicoTTS n'a pas de sens
  directement : architectures, vocabulaires et sorties différents.
- Chemin raisonnable : valider d'abord la cascade (niveau 1), puis un
  adaptateur audio (niveau 2) sur le PC si la qualité le justifie.

## Mise à jour du 18/12/2026 — PicoTTS branché dans le firmware

- PicoTTS fr-FR est maintenant intégré au firmware (`-DORBE_TTS=1`) avec un
  détokeniseur C du vocabulaire BPE 1024. Le diagnostic décode le prompt et
  les 16 tokens générés par le Transformer Q8, puis synthétise le texte.
- Essai ESP-EMU rev 1.0 réussi : 70 144 échantillons PCM 16 kHz (4,384 s),
  crête 14 266, 1 240 ms de temps émulé. Aucun son réel : pas d'I2S/ES8311.
  Voir `reports/2026-12-18-p4-tts/README.md`.
- Le reste du projet entraîné n'est pas modifié : Engram, SNN, MoE, PLE et
  JEPA restent des prototypes Python, pas des blocs du firmware. Le STT
  (Kroko-FR) reste à faire.
- **Mise à jour 18/12 : sortie I2S/ES8311 ajoutée** (`-DORBE_TTS_I2S=1`,
  `main/orbe_audio_out.c`, broches LilyGO T-Display P4). Compilée
  (`lang_p4.bin` 2 064 560 o) et exécutée en émulation où le codec est absent
  (`i2s out: off`). Le chemin « codec présent » n'a jamais tourné : pas de
  carte P4. Voir `reports/2026-12-18-p4-tts/README.md`.

## Limites

Aucun test matériel : pas de carte P4 connectée, émulateur rev 1.0 sans
Kroko-FR ni audio I2S (seul le PCM PicoTTS est compté). Les tailles, WER et
licences viennent des sources citées ; le budget PSRAM est un calcul, pas une
mesure sur carte.
