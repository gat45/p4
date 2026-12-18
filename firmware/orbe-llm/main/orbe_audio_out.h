#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Sortie audio I2S + codec ES8311 pour la LilyGO T-Display P4 (rev 1.0).
 * Reçoit du PCM mono 16 bits à 16 kHz (sortie PicoTTS) et le joue en stéréo
 * 16 bits sur le haut-parleur. Les broches viennent du dépôt LilyGO
 * (t_display_p4_config.h) : MCLK 13, BCLK 12, WS 9, DOUT 10, I2C codec 20/21,
 * expandeur XL9535 (alim 5 V) sur I2C 7/8. Aucun test sur carte à ce jour. */

bool orbe_audio_out_init(void);
bool orbe_audio_out_write(const int16_t *mono, size_t count);
void orbe_audio_out_shutdown(void);
