#pragma once
#include <stdint.h>
enum { AUDIO_IDLE, AUDIO_MIC, AUDIO_PLAY, AUDIO_WAIT, AUDIO_ERROR };
void orbe_audio_start(void);
// Atomic snapshot: high byte = mode, low byte = amplitude envelope.
uint32_t orbe_audio_state(void);
