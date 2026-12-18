#ifndef P4_ENCODER_RUNTIME_H
#define P4_ENCODER_RUNTIME_H
#include <stddef.h>
#include <stdint.h>
/* Experimental packed encoder. Input buffers point to immutable host-endian
 * arrays (packed codes little-bit-endian, FP16 values uint16_t).
 * Caller owns non-overlapping input, output and scratch buffers.
 * No global state, dynamic allocation or tokenizer/firmware dependencies. */
typedef struct {
    const uint8_t *codes;
    size_t code_bytes;
    const uint16_t *half;
    size_t half_count;
    unsigned rows, cols, bits; /* 0: FP16, 2/3: packed with G32 half scales */
} p4_enc_tensor;
typedef struct {
    unsigned vocab, max_tokens, d, layers, heads;
    const p4_enc_tensor *tensors;
    size_t tensor_count;
} p4_enc_model;
/* Tensor order: wte,wpe, each layer ln1g,ln1b,Wq,Wk,Wv,Wo,ln2g,ln2b,W1,b1,W2,b2,
   then lnfg,lnfb and predictor W,b. */
size_t p4_enc_workspace(const p4_enc_model *m, size_t n);
int p4_enc_validate(const p4_enc_model *m);
int p4_enc_forward(const p4_enc_model *m,const uint16_t *ids,size_t n,
                   float *out,size_t out_count,float *scratch,size_t scratch_count);
int p4_enc_predict(const p4_enc_model *m,const float *latent,size_t n,size_t latent_count,float *out,size_t out_count);
/* Explicit single-layer split: layer activation in/out, one layer K/V cache,
 * offline chunk. Host simulation for P4/C6, not an installed transport. */
size_t p4_enc_split_workspace(const p4_enc_model *m,size_t n);
int p4_enc_embed(const p4_enc_model *m,const uint16_t *ids,size_t n,float *out,size_t out_count);
int p4_enc_layer(const p4_enc_model *m,unsigned layer,float *activation,size_t n,
                 size_t activation_count,float *scratch,size_t scratch_count);
int p4_enc_final(const p4_enc_model *m,float *activation,size_t n,size_t activation_count);
#endif
