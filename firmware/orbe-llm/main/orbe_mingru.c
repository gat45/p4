#include "orbe_mingru.h"
#include "orbe_mingru_q8.h"
#include <math.h>
#include <stdint.h>
#include <string.h>

static float s_h[ORBE_MINGRU_D];
static float s_logits[ORBE_MINGRU_VOCAB];
static int s_ready;
static int s_int8;

static float sigmoid(float x)
{
    if (x >= 0.0f) {
        return 1.0f / (1.0f + expf(-x));
    }
    float e = expf(x);
    return e / (1.0f + e);
}

int orbe_mingru_init(void)
{
    memset(s_h, 0, sizeof(s_h));
    memset(s_logits, 0, sizeof(s_logits));
    s_ready = 1;
    return 0;
}

void orbe_mingru_reset(void)
{
    memset(s_h, 0, sizeof(s_h));
    memset(s_logits, 0, sizeof(s_logits));
}

unsigned orbe_mingru_vocab_size(void)
{
    return ORBE_MINGRU_VOCAB;
}

size_t orbe_mingru_state_bytes(void)
{
    return sizeof(s_h) + sizeof(s_logits);
}

const float *orbe_mingru_logits(void)
{
    return s_ready ? s_logits : NULL;
}

void orbe_mingru_set_int8(int enabled)
{
    s_int8 = enabled ? 1 : 0;
}

int orbe_mingru_int8(void)
{
    return s_int8;
}

int orbe_mingru_step(int tok)
{
    if (!s_ready || tok < 0 || tok >= ORBE_MINGRU_VOCAB) {
        return -1;
    }
    const int8_t *x = &ORBE_MINGRU_E[(size_t)tok * ORBE_MINGRU_D];
    float z[ORBE_MINGRU_D], c[ORBE_MINGRU_D];
    if (!s_int8) {
        for (int j = 0; j < ORBE_MINGRU_D; j++) {
            float gz = (float)ORBE_MINGRU_BZ[j] * ORBE_MINGRU_SCALE_BZ;
            float gc = (float)ORBE_MINGRU_BC[j] * ORBE_MINGRU_SCALE_BC;
            for (int i = 0; i < ORBE_MINGRU_D; i++) {
                float xv = (float)x[i] * ORBE_MINGRU_SCALE_E;
                gz += xv * ((float)ORBE_MINGRU_WZ[i * ORBE_MINGRU_D + j] * ORBE_MINGRU_SCALE_WZ);
                gc += xv * ((float)ORBE_MINGRU_WC[i * ORBE_MINGRU_D + j] * ORBE_MINGRU_SCALE_WC);
            }
            z[j] = sigmoid(gz);
            c[j] = tanhf(gc);
        }
    } else {
        /* x est déjà int8 (ligne de E) : produit exact en int32, puis échelle. */
        int32_t az[ORBE_MINGRU_D] = {0};
        int32_t ac[ORBE_MINGRU_D] = {0};
        for (int i = 0; i < ORBE_MINGRU_D; i++) {
            const int32_t xi = x[i];
            const int8_t *wz = &ORBE_MINGRU_WZ[i * ORBE_MINGRU_D];
            const int8_t *wc = &ORBE_MINGRU_WC[i * ORBE_MINGRU_D];
            for (int j = 0; j < ORBE_MINGRU_D; j++) {
                az[j] += xi * (int32_t)wz[j];
                ac[j] += xi * (int32_t)wc[j];
            }
        }
        const float swz = ORBE_MINGRU_SCALE_E * ORBE_MINGRU_SCALE_WZ;
        const float swc = ORBE_MINGRU_SCALE_E * ORBE_MINGRU_SCALE_WC;
        for (int j = 0; j < ORBE_MINGRU_D; j++) {
            float gz = (float)ORBE_MINGRU_BZ[j] * ORBE_MINGRU_SCALE_BZ + (float)az[j] * swz;
            float gc = (float)ORBE_MINGRU_BC[j] * ORBE_MINGRU_SCALE_BC + (float)ac[j] * swc;
            z[j] = sigmoid(gz);
            c[j] = tanhf(gc);
        }
    }
    for (int j = 0; j < ORBE_MINGRU_D; j++) {
        s_h[j] = (1.0f - z[j]) * s_h[j] + z[j] * c[j];
    }
    if (!s_int8) {
        for (int v = 0; v < ORBE_MINGRU_VOCAB; v++) {
            const int8_t *row = &ORBE_MINGRU_E[(size_t)v * ORBE_MINGRU_D];
            float acc = (float)ORBE_MINGRU_BO[v] * ORBE_MINGRU_SCALE_BO;
            for (int j = 0; j < ORBE_MINGRU_D; j++) {
                acc += s_h[j] * ((float)row[j] * ORBE_MINGRU_SCALE_E);
            }
            s_logits[v] = acc;
        }
    } else {
        /* h quantifié en int8 par vecteur (échelle dynamique), sortie int32. */
        int8_t hq[ORBE_MINGRU_D];
        float maxa = 0.0f;
        for (int j = 0; j < ORBE_MINGRU_D; j++) {
            float a = fabsf(s_h[j]);
            if (a > maxa) {
                maxa = a;
            }
        }
        const float sh = maxa > 0.0f ? maxa / 127.0f : 1.0f;
        for (int j = 0; j < ORBE_MINGRU_D; j++) {
            long q = lroundf(s_h[j] / sh);
            if (q > 127) q = 127;
            if (q < -127) q = -127;
            hq[j] = (int8_t)q;
        }
        const float sh_e = sh * ORBE_MINGRU_SCALE_E;
        for (int v = 0; v < ORBE_MINGRU_VOCAB; v++) {
            const int8_t *row = &ORBE_MINGRU_E[(size_t)v * ORBE_MINGRU_D];
            int32_t acc = 0;
            for (int j = 0; j < ORBE_MINGRU_D; j++) {
                acc += (int32_t)hq[j] * (int32_t)row[j];
            }
            s_logits[v] = (float)acc * sh_e + (float)ORBE_MINGRU_BO[v] * ORBE_MINGRU_SCALE_BO;
        }
    }
    for (int v = 0; v < ORBE_MINGRU_VOCAB; v++) {
        if (!isfinite(s_logits[v])) {
            return -2;
        }
    }
    return 0;
}
