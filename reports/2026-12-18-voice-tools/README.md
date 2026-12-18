# ORBE — voix hôte, outils réels, quantification et C (18 décembre 2026)

Ce rapport documente l'intégration faite après `b42fb27`. Aucun flash, aucun
build ESP-IDF, aucune carte. Aucune mesure P4/C6.

## 1. Voix STT/TTS hôte (réel, pas simulé)

- STT : `openai/whisper-tiny` via transformers, langue `fr`, CPU.
- TTS : `facebook/mms-tts-fra` (VITS), sortie mono PCM16 16 kHz.
- Pipeline : `lang-fr/voice/` (`stt.py`, `tts.py`, `pipeline.py`, `cli.py`).
- Vérifié : `ORBE_VOICE_REAL=1 python -m pytest -q tests/test_voice.py -k real`
  synthétise « Bonjour, je suis Orbe. », écrit un WAV, le relit et obtient une
  transcription contenant « orbe » ou « bonjour » (exit 0).
- CLI testée : `python -m voice.cli --text ... --out /tmp/orbe_reply.wav`
  → 16 000 Hz, 79 872 échantillons, exit 0.
- Limite : c'est un banc hôte. Les poids (plusieurs centaines de Mo) ne logent
  pas dans la PSRAM P4 ; pas de backend embarqué, pas de latence P4 mesurée.

## 2. Outils reliés à un vrai LLM

- `lang-fr/tool_calling/adapters.py` : endpoint compatible OpenAI (HTTP,
  timeout, validation stricte) et LLM local transformers avec template chat
  natif (`<tool_call>`), parsing strict puis validation par `parallel.py`.
- `cli.py` : tour complet sur snapshot immuable.
- Mesure `eval_local.py` sur 10 demandes françaises avec
  Qwen/Qwen2.5-0.5B-Instruct, CPU :

| Mesure | Résultat |
|---|---:|
| Lots valides (aucune erreur de validation) | 10/10 |
| Outil attendu | 7/10 |
| Réponse finale en texte | 10/10 |
| Erreurs | 0 |

Échecs observés : « mémoire libre » et « combien d'octets libres » appellent
`memory_fit` au lieu de `resource_status` ; « état des neurones » n'appelle
aucun outil. Un modèle 0,5 B ne suffit pas pour la fiabilité des outils.
Aucun test avec le Transformer P4 (token IDs) : il ne génère pas de JSON.

## 3. Outils portés en C (firmware, test hôte)

- `firmware/orbe-llm/main/agent_tools.{h,c}` : registre lecture seule
  (`resource_status`, `memory_fit`, `neuron_status`), validation intégrale du
  lot avant exécution, max 4 appels, IDs uniques, `bytes` borné à 2^31-1,
  aucune allocation, aucun I/O.
- `main.c` : diagnostic optionnel `ORBE_AGENT_TOOLS=1` utilisant les tailles
  heap réelles (`heap_caps_get_free_size`). `neuron_status` n'est pas exposé
  en firmware (0/0) faute d'état neuronal.
- Test C hôte compilé `-std=c11 -Wall -Wextra -Werror` : OK
  (`tests/test_agent_tools_c.py`).
- Non fait : build ESP-IDF, exécution carte, parallélisme matériel.

## 4. Quantification dynamique

- `lang-fr/precision_lab/selector.py` : sélection sous budget avec garde PPL,
  Q8 par défaut, profils expérimentaux uniquement sur opt-in explicite ; le
  résultat est une suggestion, jamais une activation automatique.
- Aucun nouveau résultat de quantification entraînée dans cette étape ; les
  chiffres restent ceux de `2026-12-18-auto-quant` (Q8 PPL 29,2858 ; INT3 G32
  QAT+KD 33,9417 ; mixte G64 34,9350 ; ternaire 50,5735). Q8 reste le défaut.

## 5. Engram / C6

- **Corrigé** : l'entraînement `engram.py` faisait un gradient numérique sur
  ~10 coordonnées par tenseur seulement. Remplacé par un gradient analytique
  (table, gate, projection) vérifié par différences finies
  (`tests/test_engram_grad.py`, 3 tests OK).
- **Récupéré** depuis le clone MemLLM et intégré : `ngram_lookup.c/h` et
  `ngram_safe.c/h` dans `firmware/orbe-llm/main/` (recherche binaire + mélange
  de logits), test hôte C OK (`tests_c/test_ngram_safe_c.py`). Ils compilent
  dans le build ESP-IDF. Aucune table binaire n'est flashée par défaut.
- C6 inchangé : radio/événements, aucun reflash C6 ; mesure SDIO p50/p95/p99
  toujours requise avant déportation d'expert.

## 6. Build ESP-IDF réel (18/12/2026)

- Chaîne : ESP-IDF 5.5 (`E:\esp\esp-idf`), cible `esp32p4`.
- `idf.py build` : **réussi** (exit 0). `lang_p4.bin` = 570 288 octets ; image
  totale 569 914 octets ; DIRAM 91 618 / 454 592 octets (20,15 %).
- Correction nécessaire : `CONFIG_BOOTLOADER_FLASH_DC_AWARE=y` ajouté à
  `sdkconfig.defaults` (sinon `spi_flash_hpm_dummy_adjust` non défini avec le
  flash 120 MHz en IDF 5.5).
- Cartes : COM4 et COM6 sont des **ESP32-S3** (erreur esptool « This chip is
  ESP32-S3, not ESP32-P4 »), COM1 ne répond pas. Aucun flash sur carte.
- **Test émulateur** : le firmware tourne dans ESP-EMU 1.6.0 (ROM P4 v1.0,
  32 Mo PSRAM) avec le build `sdkconfig.emu` + `assemble_virtual.py` : boot
  v1.0, outils exécutés, génération 16 tokens (~29 ms/token en temps émulé).
  Détails et journal : `reports/2026-12-18-emulator/`.
- Tailles de poids mesurées (`model.safetensors`) : Whisper tiny 151,1 Mo ;
  MMS-TTS-fra 145,2 Mo ; Qwen2.5-0.5B 988,1 Mo. La PSRAM P4 maximale annoncée
  est 32 Mo : les modèles voix hôtes n'y tiennent pas.

## Commandes de vérification

```sh
cd lang-fr
python -m pytest -q
cd tool_calling && python -m unittest -v
```
