#include "transformer_step.h"
#include "lang_model.h"
#include "world_guard.h"
#include "transformer_vectors.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <limits.h>
extern void host_set_heap(int,int,int);
int main(void){
    int in[3]={527,374,795},out[64];
    host_set_heap(1,0,-1);
    assert(lang_model_init()==ESP_ERR_NO_MEM);
    assert(lang_model_generate(in,3,out,1)<0);
    host_set_heap(0,0,-1);
    assert(lang_model_init()==ESP_OK);
    float maxerr=0;
    for(int t=0;t<TR_NIN;t++){
        assert(transformer_step(TR_TEST_INPUT[t])==0);
        const float *z=transformer_logits();int best=0;
        for(unsigned v=1;v<transformer_vocab_size();v++)if(z[v]>z[best])best=v;
        assert(best==TR_TEST_EXPECTED[t]);
    }
    const float *z=transformer_logits();
    for(unsigned v=0;v<transformer_vocab_size();v++)maxerr=fmaxf(maxerr,fabsf(z[v]-TR_TEST_LOGITS[v]));
    assert(maxerr<.05f);
    printf("Q8 reference %d/%d maxerr %.9g state %zu bytes\n",TR_NIN,TR_NIN,maxerr,transformer_state_bytes());
    lang_model_reset();
    assert(lang_model_generate(NULL,3,out,1)==-1);
    assert(lang_model_generate(in,0,out,1)==-1);
    assert(lang_model_generate(in,3,NULL,1)==-1);
    assert(lang_model_generate(in,3,out,INT_MAX)==-1);
    assert(lang_model_generate(in,3,out,-1)==-1);
    int bad[]={-1,1024};
    assert(lang_model_generate(bad,2,out,1)==-1);
    assert(lang_model_generate(in,3,NULL,0)==0);
    assert(transformer_position()==0);
    host_set_heap(0,1,-1);assert(!world_guard_ok());
    assert(lang_model_generate(in,3,out,1)==-2);assert(transformer_position()==0);
    host_set_heap(0,0,2);assert(lang_model_generate(in,3,out,1)==-2);assert(transformer_position()==0);
    host_set_heap(0,0,-1);
    assert(lang_model_generate(in,3,out,61)==61);assert(transformer_position()==64);
    assert(transformer_step(0)==-1);assert(lang_model_generate(in,3,out,1)==-1);
    int first=out[0];lang_model_reset();
    assert(lang_model_generate(in,3,out,1)==1&&out[0]==first);
    lang_model_deinit();assert(transformer_logits()==NULL);
    puts("boundary, allocation, fragmentation, interruption, reset, replay PASS");
}
