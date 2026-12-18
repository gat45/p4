#include "orbe_engram.h"
#include "orbe_engram_q8.h"
#include <math.h>
#include <stdint.h>

static int s_hist[ORBE_ENGRAM_NGRAM];
static unsigned s_seen;

void orbe_engram_reset(void)
{
    for (int i = 0; i < ORBE_ENGRAM_NGRAM; i++) {
        s_hist[i] = 0;
    }
    s_seen = 0;
}

unsigned orbe_engram_dim(void)
{
    return ORBE_ENGRAM_D;
}

unsigned orbe_engram_vocab(void)
{
    return ORBE_ENGRAM_VOCAB;
}

static float sigmoid(float x)
{
    if (x >= 0.0f) {
        return 1.0f / (1.0f + expf(-x));
    }
    float e = expf(x);
    return e / (1.0f + e);
}

int orbe_engram_step(int tok, float *hidden)
{
    if (hidden == NULL || tok < 0 || tok >= ORBE_ENGRAM_VOCAB) {
        return -1;
    }
    for (int i = 0; i + 1 < ORBE_ENGRAM_NGRAM; i++) {
        s_hist[i] = s_hist[i + 1];
    }
    s_hist[ORBE_ENGRAM_NGRAM - 1] = tok;
    if (s_seen < ORBE_ENGRAM_NGRAM) {
        s_seen++;
    }
    if (s_seen < ORBE_ENGRAM_NGRAM) {
        return 0;
    }
    uint32_t h = 0;
    for (int i = 0; i < ORBE_ENGRAM_NGRAM; i++) {
        h = (h * 31u + (uint32_t)s_hist[i]);
    }
    const unsigned idx = (unsigned)(h % ORBE_ENGRAM_TABLE_SIZE);
    const int8_t *row = &ORBE_ENGRAM_TABLE[idx * ORBE_ENGRAM_D];

    float gated[ORBE_ENGRAM_D];
    for (int j = 0; j < ORBE_ENGRAM_D; j++) {
        float acc = (float)ORBE_ENGRAM_GATE_B[j] * ORBE_ENGRAM_SCALE_GATE_B;
        for (int i = 0; i < ORBE_ENGRAM_D; i++) {
            acc += hidden[i] * (float)ORBE_ENGRAM_GATE_W[i * ORBE_ENGRAM_D + j] *
                   ORBE_ENGRAM_SCALE_GATE_W;
        }
        float g = sigmoid(acc);
        float emb = (float)row[j] * ORBE_ENGRAM_SCALE_TABLE;
        gated[j] = g * emb;
    }
    for (int j = 0; j < ORBE_ENGRAM_D; j++) {
        float acc = 0.0f;
        for (int i = 0; i < ORBE_ENGRAM_D; i++) {
            acc += gated[i] * (float)ORBE_ENGRAM_PROJ[i * ORBE_ENGRAM_D + j] *
                   ORBE_ENGRAM_SCALE_PROJ;
        }
        hidden[j] += acc;
    }
    return 0;
}
