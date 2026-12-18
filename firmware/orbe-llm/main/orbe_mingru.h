#pragma once
#include <stddef.h>

/* minGRU borné d224 (331 200 paramètres, V1024) : portage C de
 * lang-fr/precision_lab/p4_bounded_mingru.py, poids Q8 par tenseur dans
 * orbe_mingru_q8.h. Cellule : z = sigmoid(x Wz + bz), c = tanh(x Wc + bc),
 * h' = (1 - z) h + z c, sortie liée E : logits = h E^T + bo.
 * État h borné [-1, 1] si h0 = 0. Singleton, un seul propriétaire.
 * Deux chemins : flottant sur poids Q8 (défaut) ou activations int8
 * (x et h quantifiés) + accumulate int32 pour les produits matriciels.
 * Retour : 0 ok ; -1 entrée invalide/état non initialisé ; -2 logits non finis. */
int orbe_mingru_init(void);
void orbe_mingru_reset(void);
unsigned orbe_mingru_vocab_size(void);
size_t orbe_mingru_state_bytes(void);
const float *orbe_mingru_logits(void);
/* 0 = flottant (défaut), 1 = int8 + accumulate int32. Ne remet pas h à zéro. */
void orbe_mingru_set_int8(int enabled);
int orbe_mingru_int8(void);
int orbe_mingru_step(int tok);
