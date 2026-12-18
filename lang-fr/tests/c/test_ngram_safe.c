#include "ngram_safe.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
int main(void){
    uint8_t table[]={1,0,0,64,5,0,255,9, 2,0,0,64,6,0,128,4};
    orbe_ngram_view v;
    assert(orbe_ngram_bind(&v,table,sizeof(table))==0);
    uint8_t invalid[sizeof(table)];memcpy(invalid,table,sizeof(table));invalid[4]=0;invalid[5]=4;
    assert(orbe_ngram_bind(&v,invalid,sizeof(invalid))<0&&v.count==0);
    memcpy(invalid,table,sizeof(table));invalid[8]=1;
    assert(orbe_ngram_bind(&v,invalid,sizeof(invalid))<0);
    memcpy(invalid,table,sizeof(table));invalid[2]=16;
    assert(orbe_ngram_bind(&v,invalid,sizeof(invalid))<0);
    assert(orbe_ngram_bind(&v,table,15)<0);
    assert(orbe_ngram_bind(&v,NULL,8)<0);
    assert(orbe_ngram_bind(&v,NULL,0)==0);
    assert(orbe_ngram_bind(&v,table,sizeof(table))==0);
    float z[1024]={0},p[1024],base[1024];uint16_t g,h=1;z[3]=3;
    assert(orbe_ngram_predict(&v,&h,1,z,1024,.5f,0,base,&g)==0&&g==3);
    assert(orbe_ngram_predict(&v,&h,1,z,1024,.5f,1,p,&g)==0&&g==5);
    float sum=0;for(int i=0;i<1024;i++){sum+=p[i];assert(fabsf(p[i]-(base[i]*.5f+(i==5?.5f:0)))<1e-6f);}
    assert(fabsf(sum-1)<1e-5f);
    h=9;assert(orbe_ngram_predict(&v,&h,1,z,1024,.5f,1,p,&g)==0&&!memcmp(p,base,sizeof(p)));
    h=1024;p[0]=42;assert(orbe_ngram_predict(&v,&h,1,z,1024,.5f,1,p,&g)<0&&p[0]==42);
    z[7]=NAN;assert(orbe_ngram_predict(&v,&h,1,z,1024,.5f,1,p,&g)<0&&p[0]==42);
    z[7]=0;assert(orbe_ngram_predict(&v,NULL,0,z,1024,NAN,1,p,&g)<0);
    assert(orbe_ngram_predict(&v,NULL,0,z,1024,.5f,1,z,&g)==0&&g==3&&!memcmp(z,base,sizeof(z)));
    puts("ngram_safe: all assertions passed");return 0;
}
