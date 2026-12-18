# ORBE — capacités de l'agent (état vérifié au 18/12/2026)

Ce document synthétise les exigences agent : culture française et personnalité,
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
  et ne prouvent pas une qualité conversationnelle.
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
- Limite : aucun LLM embarqué n'a encore produit d'appels structurés valides
  mesurés sur corpus distinct ; pas de portage C ni de wiring firmware.
- Tests : `cd lang-fr/tool_calling && python -m unittest -v` (9 tests).

## 5. STT / TTS (voix)

- État : **non intégrés** dans `orbe-llm` aujourd'hui ; aucun moteur ASR/TTS
  français n'est présent ou compilé dans ce dépôt.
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

- La quantification « dynamique » ici = précision mixte par tenseur/groupe et
  sélection sous budget avec garde dev/ancre, pas un changement de bit-width à
  l'exécution. Q8 reste le défaut de production ; les en-têtes basse précision
  sont expérimentaux et ne remplacent pas `transformer_q8.h`. Aucun gain de
  vitesse ou d'énergie P4 mesuré ; SOUP (génération de données) validé seulement
  sur fixtures, aucune génération autonome approuvée.

## 7. Prochaines actions

1. Brancher le contrat `tool_calling` sur un adaptateur LLM réel et mesurer la
   validité des appels sur un corpus français disjoint (avant tout portage C).
2. Définir et tester un pipeline voix minimal côté hôte avec backends injectés,
   puis mesurer la coexistence audio/LLM sur P4.
3. Garder l'Engram N-gram/neuronal sur P4 ; mesurer la latence SDIO avant toute
   déportation d'expert vers le C6.
4. Comparer plusieurs seeds et un corpus réel inédit pour la quantification
   dynamique ; ne promouvoir aucun candidat sans garde et rollback.
