#include "p4_encoder_runtime.h"
#include <math.h>
#include <string.h>

/* Bounded dimensions guarantee arithmetic fits size_t even on 32-bit targets. */
static int dims(const p4_enc_model *m) {
    return m && m->vocab && m->vocab<=65536u && m->max_tokens && m->max_tokens<=256u &&
           m->d && m->d<=256u && m->layers && m->layers<=8u && m->heads &&
           m->heads<=m->d && !(m->d%m->heads) && m->tensors &&
           m->tensor_count==2u+12u*m->layers+4u;
}
static float half_float(uint16_t h) {
    unsigned e=(h>>10)&31u,b=h&1023u;
    float f=e?ldexpf((float)(1024u+b),(int)e-25):ldexpf((float)b,-24);
    return h&0x8000u?-f:f;
}
static unsigned code_at(const p4_enc_tensor *t,size_t k) {
    size_t p=k*t->bits, byte=p/8u; unsigned shift=(unsigned)(p%8u);
    unsigned word=t->codes[byte];
    if(shift+t->bits>8u) word|=(unsigned)t->codes[byte+1u]<<8;
    return (word>>shift)&((1u<<t->bits)-1u);
}
static int check(const p4_enc_tensor *t,unsigned rows,unsigned cols,int packed) {
    if(t->rows!=rows||t->cols!=cols||!t->half)return 0;
    size_t n=(size_t)rows*cols;
    if(!packed){
        if(t->bits||t->half_count!=n||t->codes||t->code_bytes)return 0;
        for(size_t i=0;i<n;i++)if(((t->half[i]>>10)&31u)==31u)return 0;
        return 1;
    }
    if(!t->codes||(t->bits!=2u&&t->bits!=3u)||t->code_bytes!=(n*t->bits+7u)/8u||t->half_count!=(n+31u)/32u)return 0;
    unsigned maxcode=(1u<<t->bits)-2u;
    for(size_t i=0;i<t->half_count;i++){
        uint16_t h=t->half[i];if((h&0x8000u)||((h>>10)&31u)==31u||!h)return 0;
    }
    for(size_t k=0;k<n;k++)if(code_at(t,k)>maxcode)return 0;
    return 1;
}
int p4_enc_validate(const p4_enc_model *m){
    if(!dims(m))return -1;
    unsigned d=m->d;const p4_enc_tensor *t=m->tensors;
    if(!check(t,m->vocab,d,1)||!check(t+1,m->max_tokens,d,1))return -2;
    for(unsigned l=0;l<m->layers;l++){
        const p4_enc_tensor *a=t+2u+12u*l;
        if(!check(a,1,d,0)||!check(a+1,1,d,0)||
           !check(a+2,d,d,1)||!check(a+3,d,d,1)||!check(a+4,d,d,1)||!check(a+5,d,d,1)||
           !check(a+6,1,d,0)||!check(a+7,1,d,0)||!check(a+8,d,4u*d,1)||
           !check(a+9,1,4u*d,0)||!check(a+10,4u*d,d,1)||!check(a+11,1,d,0))return -2;
    }
    const p4_enc_tensor *z=t+2u+12u*m->layers;
    if(!check(z,1,d,0)||!check(z+1,1,d,0)||!check(z+2,d,d,0)||!check(z+3,1,d,0))return -2;
    return 0;
}
static size_t work(const p4_enc_model *m,size_t n,unsigned layers) {
    if(!dims(m)||!n||n>m->max_tokens)return 0;
    return 2u*(size_t)layers*n*m->d+9u*m->d+n;
}
size_t p4_enc_workspace(const p4_enc_model *m,size_t n){return dims(m)?work(m,n,m->layers):0;}
size_t p4_enc_split_workspace(const p4_enc_model *m,size_t n){return work(m,n,1);}
static float weight(const p4_enc_tensor *t,size_t i) {
    return ((int)code_at(t,i)-(int)((1u<<(t->bits-1u))-1u))*half_float(t->half[i/32u]);
}
static void matvec(const p4_enc_tensor *t,const float *x,float *out){
    unsigned d=t->cols;memset(out,0,d*sizeof(float));
    const int off=(int)((1u<<(t->bits-1u))-1u);
    size_t k=0;float scale=0.f;
    for(unsigned i=0;i<t->rows;i++){
        float xi=x[i];
        for(unsigned c=0;c<d;c++,k++){
            if(!(k%32u))scale=half_float(t->half[k/32u]);
            const float w=(float)((int)code_at(t,k)-off)*scale;
            out[c]+=xi*w;
        }
    }
}
static void norm(const float *x,float *out,const p4_enc_tensor *g,const p4_enc_tensor *b,unsigned d){
    float mean=0.f,var=0.f;
    for(unsigned i=0;i<d;i++)mean+=x[i];
    mean/=d;
    for(unsigned i=0;i<d;i++){float z=x[i]-mean;var+=z*z;}
    float inv=1.f/sqrtf(var/d+1e-5f);
    for(unsigned i=0;i<d;i++)out[i]=(x[i]-mean)*inv*half_float(g->half[i])+half_float(b->half[i]);
}
static void embed_one(const p4_enc_model *m,unsigned idx,size_t pos,float *x){
    for(unsigned i=0;i<m->d;i++)x[i]=weight(m->tensors,(size_t)idx*m->d+i)+weight(m->tensors+1,pos*m->d+i);
}
/* K/V cache local to layer; scratch 9*d+n floats. q,norm,att,tmp,copy x and FF4d */
static void layer_one(const p4_enc_model *m,const p4_enc_tensor *a,float *x,float *k,float *v,size_t pos,float *s) {
    unsigned d=m->d,hd=d/m->heads;
    float *xn=s+d,*q=s+2u*d,*att=s+3u*d,*tmp=s+4u*d,*ff=s+5u*d,*scores=s+9u*d;
    norm(x,xn,a,a+1,d);matvec(a+2,xn,q);matvec(a+3,xn,k+pos*d);matvec(a+4,xn,v+pos*d);
    const float inv=1.f/sqrtf((float)hd);
    for(unsigned h=0;h<m->heads;h++){
        unsigned start=h*hd;float mx=-INFINITY;
        for(size_t t=0;t<=pos;t++){
            float z=0.f;for(unsigned i=0;i<hd;i++)z+=q[start+i]*k[t*d+start+i];
            z*=inv;scores[t]=z;if(z>mx)mx=z;
        }
        float den=0.f;for(size_t t=0;t<=pos;t++){scores[t]=expf(scores[t]-mx);den+=scores[t];}
        for(unsigned i=0;i<hd;i++){
            float z=0.f;for(size_t t=0;t<=pos;t++)z+=(scores[t]/den)*v[t*d+start+i];
            att[start+i]=z;
        }
    }
    matvec(a+5,att,tmp);for(unsigned i=0;i<d;i++)x[i]+=tmp[i];
    norm(x,xn,a+6,a+7,d);matvec(a+8,xn,ff);
    for(unsigned i=0;i<4u*d;i++){ff[i]+=half_float(a[9].half[i]);if(ff[i]<0.f)ff[i]=0.f;}
    matvec(a+10,ff,tmp);for(unsigned i=0;i<d;i++)x[i]+=tmp[i]+half_float(a[11].half[i]);
}
static int io(const p4_enc_model *m,const float *p,size_t n,size_t count){
    return dims(m)&&p&&n&&n<=m->max_tokens&&count>=n*m->d;
}
int p4_enc_forward(const p4_enc_model *m,const uint16_t *ids,size_t n,float *out,size_t count,float *scratch,size_t cap){
    if(p4_enc_validate(m)||!ids||!io(m,out,n,count)||!scratch||cap<p4_enc_workspace(m,n))return -1;
    for(size_t i=0;i<n;i++)if(ids[i]>=m->vocab)return -2;
    size_t nd=n*m->d;float *s=scratch+2u*m->layers*nd;
    const p4_enc_tensor *last=m->tensors+2u+12u*m->layers;
    for(size_t pos=0;pos<n;pos++){
        embed_one(m,ids[pos],pos,s);
        for(unsigned l=0;l<m->layers;l++){
            float *k=scratch+2u*l*nd,*v=k+nd;
            layer_one(m,m->tensors+2u+12u*l,s,k,v,pos,s);
        }
        norm(s,out+pos*m->d,last,last+1,m->d);
    }
    for(size_t i=0;i<nd;i++)if(!isfinite(out[i]))return -3;
    return 0;
}
int p4_enc_predict(const p4_enc_model *m,const float *x,size_t n,size_t xcount,float *out,size_t count){
    if(!io(m,x,n,xcount)||!io(m,out,n,count)||x==out)return -1;
    unsigned d=m->d;const p4_enc_tensor *z=m->tensors+2u+12u*m->layers+2u;
    if(!check(z,d,d,0)||!check(z+1,1,d,0))return -1;
    for(size_t pos=0;pos<n;pos++)for(unsigned c=0;c<d;c++){
        float v=0.f;for(unsigned i=0;i<d;i++)v+=x[pos*d+i]*half_float(z->half[i*d+c]);
        out[pos*d+c]=v+half_float(z[1].half[c]);if(!isfinite(out[pos*d+c]))return -2;
    }
    return 0;
}
/* Offline layer boundary split; pure in-process activation passing, no bus. */
int p4_enc_embed(const p4_enc_model *m,const uint16_t *ids,size_t n,float *out,size_t count){
    if(!ids||!io(m,out,n,count)||!check(m->tensors,m->vocab,m->d,1)||!check(m->tensors+1,m->max_tokens,m->d,1))return -1;
    for(size_t i=0;i<n;i++)if(ids[i]>=m->vocab)return -2;
    for(size_t i=0;i<n;i++)embed_one(m,ids[i],i,out+i*m->d);
    return 0;
}
int p4_enc_layer(const p4_enc_model *m,unsigned l,float *x,size_t n,size_t count,float *scratch,size_t cap){
    if(!io(m,x,n,count)||l>=m->layers||!scratch||cap<p4_enc_split_workspace(m,n))return -1;
    unsigned d=m->d;const p4_enc_tensor *a=m->tensors+2u+12u*l;
    if(!check(a,1,d,0)||!check(a+1,1,d,0)||!check(a+2,d,d,1)||!check(a+3,d,d,1)||!check(a+4,d,d,1)||!check(a+5,d,d,1)||!check(a+6,1,d,0)||!check(a+7,1,d,0)||!check(a+8,d,4u*d,1)||!check(a+9,1,4u*d,0)||!check(a+10,4u*d,d,1)||!check(a+11,1,d,0))return -1;
    size_t nd=n*m->d;float *s=scratch+2u*nd;
    for(size_t pos=0;pos<n;pos++)layer_one(m,m->tensors+2u+12u*l,x+pos*m->d,scratch,scratch+nd,pos,s);
    for(size_t i=0;i<nd;i++)if(!isfinite(x[i]))return -2;
    return 0;
}
int p4_enc_final(const p4_enc_model *m,float *x,size_t n,size_t count){
    if(!io(m,x,n,count))return -1;
    const p4_enc_tensor *a=m->tensors+2u+12u*m->layers;
    if(!check(a,1,m->d,0)||!check(a+1,1,m->d,0))return -1;
    for(size_t i=0;i<n;i++)norm(x+i*m->d,x+i*m->d,a,a+1,m->d);
    for(size_t i=0;i<n*m->d;i++)if(!isfinite(x[i]))return -2;
    return 0;
}
