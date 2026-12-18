# ORBE — banc voix hôte (STT/TTS français)

Ce module fournit un pipeline voix **hôte uniquement** : audio → STT français →
agent → TTS français → audio. Il ne modifie pas le firmware P4 et ne prouve
aucune coexistence audio/LLM sur 32 Mo de PSRAM.

## Backends

- **STT** : `WhisperSTT` (`openai/whisper-tiny`, transformers, CPU). Entrée
  mono, 30 s maximum ; rééchantillonnage vers 16 kHz (scipy si présent, sinon
  interpolation linéaire). Langue forcée à `fr`.
- **TTS** : `MmsTTS` (`facebook/mms-tts-fra`, VITS, transformers, CPU).
  Texte borné à 500 caractères, sortie mono PCM16 à 16 kHz.
- **Agent** : callable injecté. CLI : `echo` (local) ou `openai`
  (endpoint compatible OpenAI via `ORBE_LLM_BASE_URL`, `ORBE_LLM_MODEL`,
  `ORBE_LLM_API_KEY`).

Les modèles sont téléchargés depuis Hugging Face au premier usage puis mis en
cache local. Aucun accès réseau pendant la transcription/synthèse.

## CLI

Depuis `lang-fr` :

```sh
python -m voice.cli --text "Bonjour Orbe" --out /tmp/reply.wav
python -m voice.cli --wav question.wav --out /tmp/reply.wav --stt-model openai/whisper-tiny
python -m voice.cli --text "Explique la mémoire" --agent openai --model qwen2.5:0.5b --out /tmp/reply.wav
```

Les actions et outils ne sont pas appelés par le pipeline voix. Une action
réelle passe par `tool_calling`, avec validation, autorisation et confirmation.

## Tests

```sh
python -m pytest -q tests/test_voice.py                 # backends factices
ORBE_VOICE_REAL=1 python -m pytest -q tests/test_voice.py -k real  # round-trip réel
```

Le test réel charge Whisper tiny + MMS-TTS-fra, synthétise « Bonjour, je suis
Orbe. », relit le WAV et vérifie la transcription. Il a été exécuté avec succès
sur l'hôte le 18/12/2026.

## Candidats embarqués (étude du 18/12/2026)

- **Kroko-FR** (`esp32-pie-asr-kroko-fr`, 26,66 Mo, 2/4 bits, WER FLEURS
  français 13,11 %) exige un ESP32-P4 rev v3 (P4X) et ESP-IDF 6.1. Il ne
  tourne pas sur la LilyGO rev 1.0 ni dans l'émulateur v1.0.
- **PicoTTS français** (`jmattsson/picotts`, Apache-2.0) : ~175 Ko de code,
  1,22 Mo de ressources en flash, 1,1 Mo de RAM, PCM 16 kHz ; compatible
  rev 1.0 / IDF 5.5. Voix par formants, moins naturelle.
- **tiny-voca-fr** (4,5 M, 21,4 Mo ONNX fp32, Apache-2.0) : TTS neuronal
  français très petit, mais runtime ONNX et `espeak-ng` à porter.
- Détails, budget PSRAM et architecture de fusion :
  `reports/2026-12-18-local-voice-p4/README.md`.

## Limites

- Pas d'intégration firmware, pas de build ESP-IDF, pas de flash.
- Aucune mesure PSRAM, latence ou énergie sur P4.
- Tailles mesurées des poids (`model.safetensors`) : Whisper tiny 151,1 Mo,
  MMS-TTS-fra 145,2 Mo. La variante P4 maximale annoncée a 32 Mo de PSRAM : ces
  modèles ne tiennent pas dedans. Un déploiement embarqué exige un autre backend
  ou un serveur (C6/réseau) avec consentement et fallback local.
- Qualité française de Whisper tiny non évaluée sur corpus ; MMS-TTS n'est pas
  une voix clonée ni validée perceptivement.
