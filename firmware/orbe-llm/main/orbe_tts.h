#pragma once
#include <stdbool.h>

/* Diagnostic TTS français PicoTTS. Compte les échantillons PCM 16 kHz et
 * vérifie que le moteur produit du son. Avec ORBE_TTS_I2S, les échantillons
 * partent aussi vers le codec ES8311 (sinon ils sont comptés puis jetés). */
bool orbe_tts_init(void);
bool orbe_tts_speak(const char *text);
void orbe_tts_shutdown(void);
