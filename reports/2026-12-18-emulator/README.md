# ORBE — exécution du firmware dans ESP-EMU 1.6.0 (18 décembre 2026)

Émulateur : ESP-EMU 1.6.0 (Espressif) sous WSL2, dossier
`E:\P4-1217\emu-P4`, ROM `esp32p4_rev0_rom.elf`, eFuse simulé rev 1.0.
Aucune carte physique, aucun port série, aucun reflash C6. Journal complet :
[emu_orbe.log](emu_orbe.log).

## Construction

- Build ID : ESP-IDF 5.5, cible `esp32p4`, `build/emu`, options
  `sdkconfig.defaults` + `sdkconfig.emu` (`CONFIG_ESP32P4_SELECTS_REV_LESS_V3=y`,
  `CONFIG_ESP32P4_REV_MIN_100=y`) et `ORBE_AGENT_TOOLS=1`.
- Le build par défaut (rev >= 3.1) ne démarre pas sur cette ROM (v1.0) :
  l'émulateur refuse l'image. Le build émulé est séparé.
- Image virtuelle 16 Mio assemblée par `firmware/orbe-llm/assemble_virtual.py`
  (bootloader 0x2000, table 0x8000, app 0x10000). SHA-256 de l'image testée :
  `a68f877863445de01b1ef7ae2b27b420f4c9cf582a3f52df0840cf6bbb4810d3`.
  `lang_p4.bin` = 568 480 octets (avec outils).

## Résultats observés dans l'émulateur

- Boot : `chip revision: v1.0`, flash 16 Mo, `Found 32MB PSRAM device`,
  PSRAM 200 MHz, test mémoire SPI SRAM OK, CPU 360 MHz.
- Diagnostic outils (lecture seule, snapshot réel du heap PSRAM) :
  `agent tools: free=33264992 reserve=131072 fit131072=1`.
  `neuron_status` reste 0/0 : aucun état neuronal en firmware.
- Inférence Transformer Q8 réelle : `generated 16 tokens` à
  I (840) ms, puis toutes les ~5,46 s (délai de boucle 5 s + inférence).
  Soit ~0,47 s pour 16 tokens nouveaux après les 3 tokens de prompt, environ
  29 ms/token en temps émulé. Ce n'est **pas** une mesure sur silicium P4.
- Sortie identique à chaque cycle (greedy, prompt fixe) : tokens
  `305 402 286 108 346 46 10 10 290 305 312 411 44 323 431 354`.

## Ce que l'émulateur ne démontre pas

- Pas de mesure de latence, de débit ni d'énergie sur P4 réel.
- Pas de STT dans ce run, et pas de sortie audio I2S. Un TTS français
  PicoTTS a été ajouté ensuite : voir `../2026-12-18-p4-tts/`. Les poids
  hôtes (Whisper 151,1 Mo, MMS-TTS 145,2 Mo) dépassent toujours les 32 Mo
  de PSRAM.
- Pas de flash C6, pas de SDIO, pas de réponse sur la reprise après coupure.
- L'émulateur ne remplace pas la carte pour les périphériques audio/I2S.
