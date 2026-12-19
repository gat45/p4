# ORBE vocal — fonctions testées dans ESP-EMU (18 décembre 2026)

Build `emu_tts_i2s` (options `ORBE_AGENT_TOOLS=1 ORBE_TTS=1 ORBE_TTS_I2S=1
ORBE_MINGRU=1 ORBE_ENGRAM=1`), image virtuelle
`/e/P4-1217/emu-P4/orbe_features_1218d.virtual`, SHA-256
`f63789ddd765bf174482af8435589a684f98a1159d62eefcd8002a02a3c7aacc`.

- `lang_p4.bin` : **2 853 568 octets** (0x2b8ac0), SHA-256
  `f698fc8cfeca52c4914bd7c029b603365f10709f1abb9883616bac98274bf51e`.
- Journal de build : [../2026-12-18-p4-modules/build_emu_tts_i2s.log](../2026-12-18-p4-modules/build_emu_tts_i2s.log).
- Tests hôte `lang-fr/tests/host/run.sh` : RC=0 (7 tests Python, référence Q8
  26/26, syntaxe hôte).

## Carte co-simulée

`firmware/orbe-llm/emu/cosim_orbe_board.py` importe `cosim_tcp` (ESP-EMU 1.6.0)
et répond en I2C à l'XL9535 (0x20, SDA 7/SCL 8) et à l'ES8311 (0x18,
SDA 20/SCL 21, IDs 0x83/0x11), puis enregistre l'I2S DOUT 10 en WAV.
Commande (WSL) :

```sh
bash firmware/orbe-llm/emu/run_emu_cosim.sh \
  /mnt/e/P4-1217/emu-P4/orbe_features_1218d.virtual \
  /mnt/e/P4-1217/emu-P4/orbe_cosim_final
```

Journal firmware complet : [emu_features_cosim.log](emu_features_cosim.log).
Journal carte : [emu_features_board.log](emu_features_board.log).
Audio capturé : [emu_features_audio.wav](emu_features_audio.wav), SHA-256
`5c50d68428d28c91602e33665dd34d176fad34df4c200f573acdeb77b0dad289`.

Résultat carte :

- `XL9535 power enabled (5V on)` côté firmware ; co-sim `xl9535 writes=2
  out0=fe 5v=1`.
- `ES8311 ready: 16000 Hz, 16 bits, stereo, i2c=0x18` ; co-sim `es8311
  writes=45 acks=0 xu00=80 x31=00 x32=c0`.
- I2S `16000 Hz 2ch 16bit` ; WAV **1 627 200 octets**, 406 800 trames,
  25 425 ms, pic 16 391, 371 262 échantillons non nuls.
- 9 écritures `i2s out: on rejected=0`, 5 tours `tts: ok chunks=2` (ou 1 pour
  minGRU), aucune ligne `E (` ni panique.

## Séquence injectée par l'UART

| Étape | Entrée | Sortie / journal |
|---|---|---|
| Démarrage | tour auto « Le petit chat » | ` était très fatigué.\n\nIl était une fois, il y` ; 2 chunks TTS ; `turn 1 done ctx=19` |
| Prompt libre | `Le chien` | ` et il y avait une petite fille nommée Lily. Elle aimait jouer avec ses amis` ; 2 chunks ; `turn 2 done ctx=37` |
| Sampling | `/sample 0.8 20 Le petit chat` | `sample: temp=0.80 topk=20 seed=1` ; texte différent `onsuillaient. Un jour, Timmy s'était un petit c` ; 2 chunks ; `turn 3 done ctx=56` |
| Multi-tours + reset plein | `Et le chat ?` | `context full (56 + 6 + 16 > 64): reset` ; texte ` Il a dit : "Je suis désolé, je peux pas. Tu` ; 2 chunks ; `turn 4 done ctx=22` |
| minGRU + TTS | `/mingru Le petit chat` | `mingru gen(int8): .` ; `tts chunk: .` ; 1 chunk ; `i2s out: on rejected=0` |
| Outils | `/tools` | `tools: free=32147672 reserve=131072 fit=1 neurons=0/0 audio=0` |
| Aide | `/help` | `commands: <texte> | /reset | /sample <temp> <topk> <texte> | /mingru <texte> | /tools` |
| Reset | `/reset` | `reset: ctx=0` |

Limites visibles : le français reste limité (qualité 327 840 paramètres), le
sampling produit une phrase différente mais pas nécessairement cohérente, et
minGRU seul sort seulement `.` sur ce prompt. Ce sont des sorties émulées.

## Repli sans codec

Essai avec `cosim_orbe_board.py --absent es8311,xl9535` :
[emu_absent_cosim.log](emu_absent_cosim.log),
[emu_absent_board.log](emu_absent_board.log).

- `W orbe_audio: XL9535 not present; power rails unchanged`
- `W orbe_audio: ES8311 init failed: ESP_ERR_INVALID_STATE`
- PicoTTS fonctionne (`pcm ok`), mais `i2s out: off rejected=0`.
- `tts: ok chunks=2`, `turn 1 done ctx=19`, prompt libre `Le chien` →
  `turn 2 done ctx=37`. WAV vide (0 octet) car aucune écriture I2S.

## Toujours hors émulateur

Audio silicium réel (XL9535, ES8311, haut-parleur), vitesse réelle P4,
flash/partitions de la carte, micro/STT/wake word, Wi-Fi/OTA, écran TFT et
tactile. Les commandes `/tools` restent un diagnostic en lecture seule.
