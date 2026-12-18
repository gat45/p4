/* Host reference decoder for experimental P4 encoder G32 weights.
 * No global state or allocation. Not the production firmware kernel. */
#include <stdint.h>
#include <stddef.h>
#include <math.h>

static int positive_half(uint16_t h, float *result) {
    unsigned e=(h>>10)&31u,m=h&1023u;
    if ((h&0x8000u) || e==31u || (e==0u && m==0u)) return -1;
    *result=e ? ldexpf((float)(1024u+m),(int)e-25) : ldexpf((float)m,-24);
    return 0;
}
int p4_g32_decode(const uint8_t *codes,size_t bytes,const uint16_t *scales,size_t groups,
                  int bits,size_t count,float *out,size_t out_count) {
    if(!codes||!scales||!out||(bits!=2&&bits!=3)||!count||count>(SIZE_MAX-7)/(unsigned)bits||
       bytes!=(count*(unsigned)bits+7)/8||groups!=(count+31)/32||out_count<count) return -1;
    const unsigned limit=(1u<<(bits-1))-1u,mask=(1u<<bits)-1u;
    for(size_t i=0;i<count;i++){
        size_t pos=i*(unsigned)bits,j=pos/8;unsigned sh=(unsigned)(pos%8);
        unsigned word=codes[j];if(sh+(unsigned)bits>8u){if(j+1>=bytes)return -1;word|=(unsigned)codes[j+1]<<8;}
        unsigned code=(word>>sh)&mask;if(code>2u*limit)return -2;
        float scale;if(positive_half(scales[i/32],&scale))return -3;
        out[i]=((int)code-(int)limit)*scale;
    }
    return 0;
}
