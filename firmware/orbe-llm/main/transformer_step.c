#include "transformer_step.h"
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <esp_heap_caps.h>
#ifdef TR_QUANT_HEADER
#include TR_QUANT_HEADER
#else
#include "transformer_q8.h"
#endif
#ifdef TR_PACK_BITS
typedef uint8_t tr_matrix_t;
/* Fields are packed LSB first; the last read never goes beyond the array. */
static inline int matrix_at(const tr_matrix_t *p, unsigned i) {
    unsigned bit=i*TR_PACK_BITS, shift=bit&7u, x=p[bit>>3];
    if(shift+TR_PACK_BITS>8u)x|=(unsigned)p[(bit>>3)+1]<<8;
    return (int)((x>>shift)&((1u<<TR_PACK_BITS)-1u))-TR_PACK_OFFSET;
}
#else
typedef int8_t tr_matrix_t;
static inline int matrix_at(const tr_matrix_t *p,unsigned i){return p[i];}
#endif
_Static_assert(TR_L==3 && TR_D==TR_H*TR_HD,"export/runtime shape mismatch");
typedef struct {
    float k[TR_L][TR_T][TR_D], v[TR_L][TR_T][TR_D];
    float logits[TR_VOCAB]; /* reusable output, no 4KiB stack allocation */
    unsigned pos;
} tr_state;
static tr_state *state;
int transformer_init(void) {
    if (!state) state=heap_caps_calloc(1,sizeof(*state),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
    if (!state) return -1;
    transformer_reset();
    return 0;
}
void transformer_reset(void) {if(state) state->pos=0;}
void transformer_deinit(void) {if(state)heap_caps_free(state);state=NULL;}
unsigned transformer_position(void){return state?state->pos:0;}
unsigned transformer_capacity(void){return TR_T;}
unsigned transformer_vocab_size(void){return TR_VOCAB;}
size_t transformer_state_bytes(void){return sizeof(tr_state);}
const float *transformer_logits(void){return state?state->logits:NULL;}

static const tr_matrix_t *const WQ[TR_L] = { TR_WQ_0, TR_WQ_1, TR_WQ_2 };
static const float  *SQ[TR_L] = { TR_WQ_0_SCALE, TR_WQ_1_SCALE, TR_WQ_2_SCALE };
static const tr_matrix_t *const WK[TR_L] = { TR_WK_0, TR_WK_1, TR_WK_2 };
static const float  *SK[TR_L] = { TR_WK_0_SCALE, TR_WK_1_SCALE, TR_WK_2_SCALE };
static const tr_matrix_t *const WV[TR_L] = { TR_WV_0, TR_WV_1, TR_WV_2 };
static const float  *SV[TR_L] = { TR_WV_0_SCALE, TR_WV_1_SCALE, TR_WV_2_SCALE };
static const tr_matrix_t *const WO[TR_L] = { TR_WO_0, TR_WO_1, TR_WO_2 };
static const float  *SO[TR_L] = { TR_WO_0_SCALE, TR_WO_1_SCALE, TR_WO_2_SCALE };
static const tr_matrix_t *const W1[TR_L] = { TR_W1_0, TR_W1_1, TR_W1_2 };
static const float  *S1[TR_L] = { TR_W1_0_SCALE, TR_W1_1_SCALE, TR_W1_2_SCALE };
static const tr_matrix_t *const W2[TR_L] = { TR_W2_0, TR_W2_1, TR_W2_2 };
static const float  *S2[TR_L] = { TR_W2_0_SCALE, TR_W2_1_SCALE, TR_W2_2_SCALE };
static const int8_t *B1[TR_L] = { TR_B1_0, TR_B1_1, TR_B1_2 };
static const float  *SB1[TR_L] = { &TR_B1_0_SCALE, &TR_B1_1_SCALE, &TR_B1_2_SCALE };
static const int8_t *B2[TR_L] = { TR_B2_0, TR_B2_1, TR_B2_2 };
static const float  *SB2[TR_L] = { &TR_B2_0_SCALE, &TR_B2_1_SCALE, &TR_B2_2_SCALE };
static const int8_t *LN1G[TR_L] = { TR_LN1G_0, TR_LN1G_1, TR_LN1G_2 };
static const float  *SLN1G[TR_L] = { &TR_LN1G_0_SCALE, &TR_LN1G_1_SCALE, &TR_LN1G_2_SCALE };
static const int8_t *LN1B[TR_L] = { TR_LN1B_0, TR_LN1B_1, TR_LN1B_2 };
static const float  *SLN1B[TR_L] = { &TR_LN1B_0_SCALE, &TR_LN1B_1_SCALE, &TR_LN1B_2_SCALE };
static const int8_t *LN2G[TR_L] = { TR_LN2G_0, TR_LN2G_1, TR_LN2G_2 };
static const float  *SLN2G[TR_L] = { &TR_LN2G_0_SCALE, &TR_LN2G_1_SCALE, &TR_LN2G_2_SCALE };
static const int8_t *LN2B[TR_L] = { TR_LN2B_0, TR_LN2B_1, TR_LN2B_2 };
static const float  *SLN2B[TR_L] = { &TR_LN2B_0_SCALE, &TR_LN2B_1_SCALE, &TR_LN2B_2_SCALE };

static void layernorm(float *x, const int8_t *gq, const float *gs, const int8_t *bq, const float *bs) {
    float mean=0,var=0;
    for (int i=0;i<TR_D;i++) mean+=x[i];
    mean/=TR_D;
    for (int i=0;i<TR_D;i++){ float dv=x[i]-mean; var+=dv*dv; }
    var/=TR_D;
    float inv=1.0f/sqrtf(var+1e-5f);
    for (int i=0;i<TR_D;i++){
        float g=(float)gq[i]*gs[0];
        float b=(float)bq[i]*bs[0];
        x[i]=((x[i]-mean)*inv)*g + b;
    }
}

int transformer_step(int tok) {
    if(!state || tok<0 || tok>=TR_VOCAB || state->pos>=TR_T)return -1;
    const int curpos=(int)state->pos;
    float *logits_out=state->logits;
    float x[TR_D];
    for (int i=0;i<TR_D;i++)
        x[i] = (float)matrix_at(TR_WTE, tok*TR_D+i)*TR_WTE_SCALE[tok] + (float)matrix_at(TR_WPE, curpos*TR_D+i)*TR_WPE_SCALE[curpos];
    for (int l=0;l<TR_L;l++){
        /* ln1 */
        float xr[TR_D]; memcpy(xr,x,sizeof(x));
        layernorm(xr, LN1G[l], SLN1G[l], LN1B[l], SLN1B[l]);
        float q[TR_D],k[TR_D],v[TR_D];
        for (int o=0;o<TR_D;o++){ float acc=0; for (int i=0;i<TR_D;i++) acc += xr[i]*(float)matrix_at(WQ[l], i*TR_D+o)*SQ[l][i]; q[o]=acc; }
        for (int o=0;o<TR_D;o++){ float acc=0; for (int i=0;i<TR_D;i++) acc += xr[i]*(float)matrix_at(WK[l], i*TR_D+o)*SK[l][i]; k[o]=acc; }
        for (int o=0;o<TR_D;o++){ float acc=0; for (int i=0;i<TR_D;i++) acc += xr[i]*(float)matrix_at(WV[l], i*TR_D+o)*SV[l][i]; v[o]=acc; }
        /* store kv */
        for (int i=0;i<TR_D;i++){ state->k[l][curpos][i]=k[i]; state->v[l][curpos][i]=v[i]; }
        /* attention per head */
        float attn[TR_D]; memset(attn,0,sizeof(attn));
        for (int h=0;h<TR_H;h++){
            int off=h*TR_HD;
            /* scores over positions 0..curpos */
            float scores[TR_T];
            for (int t=0;t<=curpos;t++){
                float acc=0.0f;
                for (int i=0;i<TR_HD;i++) acc += q[off+i]*state->k[l][t][off+i];
                scores[t]=acc/sqrtf((float)TR_HD);
            }
            /* softmax */
            float mx=scores[0];
            for (int t=1;t<=curpos;t++) if (scores[t]>mx) mx=scores[t];
            float ex[TR_T],sum=0;
            for (int t=0;t<=curpos;t++){ ex[t]=expf(scores[t]-mx); sum+=ex[t]; }
            for (int t=0;t<=curpos;t++) ex[t]/=sum;
            /* attnh */
            float ah[TR_HD]; memset(ah,0,sizeof(ah));
            for (int t=0;t<=curpos;t++)
                for (int i=0;i<TR_HD;i++) ah[i]+=ex[t]*state->v[l][t][off+i];
            for (int i=0;i<TR_HD;i++) attn[off+i]=ah[i];
        }
        float attnout[TR_D];
        for (int o=0;o<TR_D;o++){ float acc=0; for (int j=0;j<TR_D;j++) acc += attn[j]*(float)matrix_at(WO[l], j*TR_D+o)*SO[l][j]; attnout[o]=acc; }
        /* residual x1 = x + attnout */
        float x1[TR_D];
        for (int i=0;i<TR_D;i++) x1[i]=x[i]+attnout[i];
        /* ln2 */
        float x2r[TR_D]; memcpy(x2r,x1,sizeof(x1));
        layernorm(x2r, LN2G[l], SLN2G[l], LN2B[l], SLN2B[l]);
        float a[TR_F];
        for (int o=0;o<TR_F;o++){
            float acc=(float)B1[l][o]*SB1[l][0];
            for (int j=0;j<TR_D;j++) acc += x2r[j]*(float)matrix_at(W1[l], j*TR_F+o)*S1[l][j];
            a[o]=acc;
        }
        float r[TR_F];
        for (int i=0;i<TR_F;i++) r[i] = a[i]>0 ? a[i] : 0.0f;
        float y[TR_D];
        for (int o=0;o<TR_D;o++){
            float acc=(float)B2[l][o]*SB2[l][0];
            for (int j=0;j<TR_F;j++) acc += r[j]*(float)matrix_at(W2[l], j*TR_D+o)*S2[l][j];
            y[o]=acc;
        }
        /* residual */
        for (int i=0;i<TR_D;i++) x[i]=x1[i]+y[i];
    }
    /* final ln */
    float xf[TR_D]; memcpy(xf,x,sizeof(x));
    // layernorm with LNFG/LNFB (scalars? they are arrays size d)
    float mean=0,var=0;
    for (int i=0;i<TR_D;i++) mean+=xf[i];
    mean/=TR_D;
    for (int i=0;i<TR_D;i++){ float dv=xf[i]-mean; var+=dv*dv; }
    var/=TR_D;
    float inv=1.0f/sqrtf(var+1e-5f);
    for (int i=0;i<TR_D;i++){
        float g=(float)TR_LNFG[i]*TR_LNFG_SCALE;
        float b=(float)TR_LNFB[i]*TR_LNFB_SCALE;
        xf[i]=((xf[i]-mean)*inv)*g + b;
    }
    /* logits = xf @ wte.T  (tied) : out[v] = sum_i xf[i] * wte[v*TR_D+i]*scale[v] */
    for (int v=0;v<TR_VOCAB;v++){
        float s=TR_WTE_SCALE[v];
        float acc=0.0f;
        for (int i=0;i<TR_D;i++) acc += xf[i] * (float)matrix_at(TR_WTE, v*TR_D+i)*s;
        logits_out[v]=acc;
    }
    for(int i=0;i<TR_VOCAB;i++)if(!isfinite(logits_out[i]))return -2;
    state->pos++;
    return 0;
}
