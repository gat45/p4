# ORBE — capacités de l'agent (état vérifié au 18/12/2026)

Build ESP-IDF 5.5 pour `esp32p4` vérifié le 18/12/2026 (`lang_p4.bin`
570 288 octets, image 569 914 octets). Le firmware tourne aussi dans ESP-EMU
1.6.0 (ROM P4 v1.0) : boot v1.0, 32 Mo PSRAM, outils exécutés, génération
16 tokens (~29 ms/token en temps émulé). Aucune carte P4 connectée : pas de
flash ni de mesure silicium. Ce document synthétise les exigences agent : culture française et personnalité,
données MemLLM privées, Engram et déport C6, outils, STT/TTS et quantification
dynamique. Il distingue ce qui est intégré et testé côté hôte de ce qui reste
une exigence ou une piste non déployée. Aucun flash ni build ESP-IDF n'a été fait.

## 1. Culture française et personnalité

- `CULTURE_FRANCAISE.md` (racine) reprend le fichier MemLLM privé `b3b89c8` :
  philosophie, littérature, musique, cinéma, humour/sketches, argumentation et
  rhétorique, biais cognitifs, expressions françaises/second degré, culture
  populaire.
- `lang-fr/agent_personality.py` pointe vers ce fichier dans le préfixe de
  prompt ; le prompt C (`firmware/orbe-llm/agent_personality.h` et sa copie
  d'intégration P4) porte la même référence.
- SHA-256 de `CULTURE_FRANCAISE.md` :
  `e562a6b80752e25458def3860d63c000abde6b57b0b161c6457c72b19d463401`.
- Limite : la culture est une consigne de prompt et une base de références ;
  aucune évaluation de conversation ou de connaissance culturelle n'a été
  refaite après ajout.

## 2. Données MemLLM privées (plage `e687528..b3b89c8`)

- `e687528` : résultats vérifiés ORBE V2, seed 0, 4 époques, config V260/T16/d32/L2,
  26 240 paramètres ; Q4 2,6054 b/t, top-1 46,01 %, 18 128 octets Q4.
  Archive versionnée : `lang-fr/results/orbe_v2_verified/` (JSON + tokenizer,
  SHA-256 JSON `becc8fe17654268f78d77737fa8301f8e4cc541b70ed3bebfe3007e72d78b951`).
  Le `.npz` est copié dans `lang-fr/artifacts/` (ignoré par Git, comme les
  autres poids).
- `b3b89c8` : `CULTURE_FRANCAISE.md` + mise à jour `agent_personality.py`.
- Ne pas publier ces données privées hors du dépôt P4 ; pas de copie vers un
  dépôt public ou un rapport externe.

## 3. Engram et déport sur C6

Document de référence copié depuis MemLLM : `C6_DISTRIBUTED_ENGRAM.md`.
SHA-256 : `3e671bcbe314554ce0b5e02ce79d9f76710355580def8999c4627ceeb826fc2a`.

- **Engram neuronal** : implémenté côté hôte dans `lang-fr/engram.py` (table de
  hash n-gram, gate dépendant du hidden, intégration dans les couches) et repris
  dans `lang-fr/orbe_v3.py`. Ce n'est pas un composant firmware validé.
- **N-gram statistique** : distinct de l'Engram neuronal et de la spéculation
  (voir `N_GRAM_ENGRAM.md`). Les gains top-1/b-o concernent un corpus répétitif
  et ne prouvent pas une qualité conversationnelle. `ngram_lookup.c` et
  `ngram_safe.c` (recherche binaire + mélange de logits) sont dans
  `firmware/orbe-llm/main/` et compilent ; test hôte C OK. Aucune table binaire
  n'est flashée par défaut.
- **Correction Engram** : `lang-fr/engram.py` utilisait un gradient numérique
  sur seulement ~10 coordonnées par tenseur. Remplacé par un gradient
  analytique (table, gate, projection) vérifié par différences finies
  (`tests/test_engram_grad.py`).
- **C6 stock = radio et événements** (Wi-Fi 6/BLE via ESP-Hosted). Le C6 ne
  reçoit ni le LLM ni les poids par défaut ; aucun reflash C6 n'est autorisé ici.
  Un mini-expert/SNN asynchrone (1–10 Hz) n'est envisageable qu'après un nouveau
  firmware C6 autorisé et des mesures de RTT SDIO p50/p95/p99.
- **Décision actuelle** : LLM, Engram/N-gram, experts partagés et PLE restent sur
  P4 (PSRAM/flash) ; le C6 reste sur la radio. Ne pas déporter le chemin chaud
  des tokens sans mesure `T_C6_calcul + RTT < T_P4_calcul`.
- **Tailles indicatives** du document : table Engram d16 = 10–40 Ko (1k–4k
  entrées), d32 = 144–288 Ko (8k–16k) hors index/projection ; mini-expert
  16→32→8 = 432 o Q4 ; expert rang16 = 8,44 KiB. Ce sont des estimations de
  stockage, pas des mesures P4/C6.

## 4. Outils (tool calling)

- Prototype hôte importé dans `lang-fr/tool_calling/` (branche
  `experiment/orbe-parallel-tool-calling`) : contrat JSON strict, lot de 4 appels
  maximum, 2 workers, snapshot immuable, 3 outils locaux en lecture seule
  (`resource_status`, `memory_fit`, `neuron_status`).
- Aucun shell, réseau, accès matériel ou registre arbitraire. Le lot complet est
  validé avant toute exécution ; `run_turn` impose un second tour final sans
  nouvel appel.
- `lang-fr/router.py:tool_candidate` reste une **suggestion conservatrice**
  (abstention si demande non explicite/ambiguë/négative) ; elle n'autorise ni
  n'exécute rien. Toute action réelle exige une liste blanche, une validation
  d'arguments, une autorisation et une confirmation.
- Adaptateurs réels ajoutés : `adapters.py` (endpoint compatible OpenAI et
  LLM local transformers avec template chat natif), `cli.py` (tour complet).
- Mesure hôte du 18/12/2026 (`eval_local.py`, Qwen/Qwen2.5-0.5B-Instruct,
  10 demandes françaises) : 10/10 lots valides, 7/10 outils attendus,
  10/10 réponses finales, 0 erreur. Un 0,5 B se trompe encore d'outil.
- Portage C : `firmware/orbe-llm/main/agent_tools.{h,c}` (validation complète
  avant exécution, 4 appels max, lecture seule, sans allocation/I/O), diagnostic
  optionnel `-DORBE_AGENT_TOOLS=1` dans `main.c` ; test C hôte OK.
- Limite : aucun LLM embarqué (token IDs) ne produit de JSON ; build ESP-IDF et
  exécution ESP-EMU OK, mais aucun test sur carte P4 réelle.
- Tests : `cd lang-fr/tool_calling && python -m unittest -v` (15 tests) et
  `lang-fr/tests/test_agent_tools_c.py`.

## 5. STT / TTS (voix)

- État : **banc hôte intégré et vérifié** dans `lang-fr/voice/` (Whisper tiny
  pour le STT français, MMS-TTS-fra pour le TTS, pipeline audio → texte →
  agent → audio, CLI). Round-trip réel TTS→STT exécuté avec succès.
- État firmware : **toujours non intégré** dans `orbe-llm` ; poids mesurés :
  Whisper tiny 151,1 Mo, MMS-TTS-fra 145,2 Mo, pour une PSRAM P4 maximale de
  32 Mo. Aucune mesure PSRAM/latence P4 sur carte.
- Ce que disent les rapports :
  - `reports/2026-12-18-model-first/README.md` signale l'ASR `esp32-pie-asr`
    (65,7 M, ~26,65 Mo de poids, 0,90/1,28 s rapportés, version française v1.2
    annoncée) : inspecté, **non compilé ni intégré** ; aucune coexistence
    ASR 26 Mo + LLM sur 32 Mo PSRAM n'est démontrée.
  - Les reverse reports notent que le TTS esp-sr disponible est chinois ; pas
    de TTS français local validé. Les chemins audio existants (I2S/ES8311,
    WakeNet/VAD, Opus) viennent d'autres projets et ne sont pas branchés ici.
- Chemin cible : entrée micro/I2S → VAD/wake → STT (local si budget PSRAM
  mesuré, sinon serveur via C6 avec consentement et fallback local) → LLM ORBE →
  TTS (local ou serveur) → I2S. Contraintes : pas d'allocation dans les callbacks
  audio, texte borné, confirmation pour actions, fonctionnement local sans réseau.
- Prochaine étape discriminante : choisir local vs serveur, mesurer PSRAM/cycles,
  puis seulement ajouter une tache audio et un contrat de messages.

## 6. Quantification dynamique

- Outils hôtes : `lang-fr/precision_lab/auto_train.py` (sélection mixte sous
  budget, QAT+KD, checkpoints, reprise bornée) et `lang-fr/quant_transformer.py`
  (requantification par ligne, G32/G64, ternaire/INT3/INT4 empaquetés),
  rapports `reports/2026-12-18/README.md` et `reports/2026-12-18-auto-quant/README.md`.
- Résultats audit (même split, 66 944 tokens cibles) :

  | Profil | Payload (o) | PPL | Top-1 |
  |---|---:|---:|---:|
  | Q8 référence | 340 340 | 29,2858 | 27,67 % |
  | INT3 G32 QAT+KD | 144 756 | 33,9417 | 25,31 % |
  | Mixte G64 QAT+KD | 136 500 | 34,9350 | 24,72 % |
  | Ternaire G32 QAT+KD | 104 052 | 50,5735 | 20,58 % |

- Sélection sous budget : `lang-fr/precision_lab/selector.py` (Q8 par défaut,
  profils expérimentaux sur opt-in, garde PPL, suggestion seulement).
- La quantification « dynamique » ici = précision mixte par tenseur/groupe et
  sélection sous budget avec garde dev/ancre, pas un changement de bit-width à
  l'exécution. Q8 reste le défaut de production ; les en-têtes basse précision
  sont expérimentaux et ne remplacent pas `transformer_q8.h`. Aucun gain de
  vitesse ou d'énergie P4 mesuré ; SOUP (génération de données) validé seulement
  sur fixtures, aucune génération autonome approuvée.

## 7. Prochaines actions

1. Tester les outils sur un corpus plus large et un modèle plus fort ; mesurer
   la coexistence audio/LLM sur P4 avec un vrai build ESP-IDF.
2. Choisir un backend voix embarqué (local contraint ou serveur avec
   consentement) et mesurer PSRAM/latence sur carte.
3. Garder l'Engram N-gram/neuronal sur P4 ; mesurer la latence SDIO avant toute
   déportation d'expert vers le C6.
4. Comparer plusieurs seeds et un corpus réel inédit pour la quantification
   dynamique ; ne promouvoir aucun candidat sans garde et rollback.
