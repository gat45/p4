#pragma once
#include <stddef.h>

/* Engram : mémoire conditionnelle de n-grams, portage C de lang-fr/engram.py.
 * Table 4096 × 64, gate 64 × 64, gate_b 64, proj 64 × 64, n-gram 3,
 * vocabulaire 512 (270 400 paramètres, poids Q8 dans orbe_engram_q8.h).
 * Ces dimensions sont celles du Transformer artifacts/transformer.npz
 * (V512, d64) ; elles ne correspondent pas au Transformer P4 du firmware
 * (V1024, d96, L3). Module autonome, non branché dans main.c.
 * Singleton, un seul propriétaire. */
void orbe_engram_reset(void);
/* Ajoute la contribution Engram du token tok au hidden (D = 64) :
 *   emb  = table[hash(3 derniers tokens)]
 *   gate = sigmoid(hidden @ gate_W + gate_b)
 *   hidden += (gate * emb) @ proj
 * Sans effet tant que moins de 3 tokens ont été vus (fenêtre incomplète),
 * comme engram_lookup côté Python (vecteur nul).
 * Retourne 0, ou -1 si hidden == NULL ou tok hors [0, 512). */
int orbe_engram_step(int tok, float *hidden);
unsigned orbe_engram_dim(void);
