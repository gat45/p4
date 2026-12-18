#pragma once
#include <stddef.h>

/* minGRU borné d224 (331 200 paramètres, V1024) : portage C de
 * lang-fr/precision_lab/p4_bounded_mingru.py, poids Q8 par tenseur dans
 * orbe_mingru_q8.h. Cellule : z = sigmoid(x Wz + bz), c = tanh(x Wc + bc),
 * h' = (1 - z) h + z c, sortie liée E : logits = h E^T + bo.
 * État h borné [-1, 1] si h0 = 0. Singleton, un seul propriétaire.
 * Retour : 0 ok ; -1 entrée invalide/état non initialisé ; -2 logits non finis. */
int orbe_mingru_init(void);
void orbe_mingru_reset(void);
unsigned orbe_mingru_vocab_size(void);
size_t orbe_mingru_state_bytes(void);
const float *orbe_mingru_logits(void);
int orbe_mingru_step(int tok);
