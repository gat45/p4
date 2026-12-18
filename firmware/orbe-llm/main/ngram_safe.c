#include "ngram_safe.h"
#include "ngram_lookup.h"
#include <math.h>
static uint32_t key32(const uint8_t *p){
    return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
int orbe_ngram_bind(orbe_ngram_view *v,const uint8_t *bytes,size_t size){
    if(!v)return -1;
    v->bytes=NULL; v->count=0;
    if((!bytes&&size)||size%8)return -1;
    uint32_t prev=0;
    for(size_t i=0;i<size/8;i++){
        const uint8_t *p=bytes+i*8;
        uint32_t k=key32(p),n=k>>30, payload=k&UINT32_C(0x3fffffff);
        unsigned tok=p[4]|((unsigned)p[5]<<8);
        if(n==0|| (n<3 && (payload>>(10*n))) || (i&&k<=prev)
           ||tok>=1024||p[6]==0||p[7]==0)return -1;
        prev=k;
    }
    v->bytes=bytes;v->count=size/8;return 0;
}
int orbe_ngram_predict(const orbe_ngram_view *v,const uint16_t *history,size_t len,
                       const float *logits,size_t vocab,float alpha,int allow_memory,
                       float *out,uint16_t *greedy){
    if(!logits||!out||!greedy||vocab!=1024||!isfinite(alpha)||alpha<0||alpha>1
       ||(len&&!history))return -1;
    float mx=-INFINITY;
    for(size_t i=0;i<vocab;i++){
        if(!isfinite(logits[i]))return -1;
        if(logits[i]>mx)mx=logits[i];
    }
    uint16_t token=0;uint8_t conf=0;float w=0;
    if(allow_memory&&alpha>0&&len&&v&&v->count){
        int rc=orbe_ngram_lookup(v->bytes,v->count,history,len,&token,&conf);
        if(rc<0)return -1;
        if(rc==1)w=alpha*((float)conf/255.0f);
    }
    float total=0;
    for(size_t i=0;i<vocab;i++){out[i]=expf(logits[i]-mx);total+=out[i];}
    float inv=(1-w)/total;
    uint16_t best=0;
    for(size_t i=0;i<vocab;i++){
        out[i]*=inv;
        if(i==token)out[i]+=w;
        if(out[i]>out[best])best=(uint16_t)i;
    }
    *greedy=best;return 0;
}
