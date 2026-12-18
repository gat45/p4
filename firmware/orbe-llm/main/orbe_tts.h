#pragma once
#include <stdbool.h>

/* Diagnostic TTS français PicoTTS. Sans sortie audio : compte les échantillons
 * PCM 16 kHz et vérifie que le moteur produit du son. */
bool orbe_tts_init(void);
bool orbe_tts_speak(const char *text);
void orbe_tts_shutdown(void);
