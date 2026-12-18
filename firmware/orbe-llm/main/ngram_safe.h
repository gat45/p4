#ifndef ORBE_NGRAM_SAFE_H
#define ORBE_NGRAM_SAFE_H
#include <stddef.h>
#include <stdint.h>
/* Borrowed immutable bytes, validated once. Caller verifies model/tokenizer
 * identity and file SHA-256 before binding. No heap ownership. */
typedef struct { const uint8_t *bytes; size_t count; } orbe_ngram_view;
int orbe_ngram_bind(orbe_ngram_view *v,const uint8_t *bytes,size_t size);
/* On success, normalized probabilities and greedy token (lowest ID on tie).
 * On any invalid input return -1 without writing output. On miss, or when
 * allow_memory=0, compute unmodified base softmax. logits and out may alias. */
int orbe_ngram_predict(const orbe_ngram_view *v,const uint16_t *history,size_t len,
                       const float *logits,size_t vocab,float alpha,int allow_memory,
                       float *out,uint16_t *greedy);
#endif
