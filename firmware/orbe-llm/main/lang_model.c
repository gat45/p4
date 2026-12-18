#include "lang_model.h"
#include "transformer_step.h"
#include "world_guard.h"
#include <stdbool.h>

esp_err_t lang_model_init(void) {
    return transformer_init()==0?ESP_OK:ESP_ERR_NO_MEM;
}
void lang_model_reset(void) { transformer_reset(); }
void lang_model_deinit(void) { transformer_deinit(); }
int lang_model_generate(const int *prompt_ids,int n_prompt,int *out_ids,int max_new) {
    unsigned pos=transformer_position(),cap=transformer_capacity(),vocab=transformer_vocab_size();
    if(!transformer_logits() || !prompt_ids || n_prompt<=0 || max_new<0 ||
       (max_new && !out_ids) || pos>cap ||
       (unsigned)n_prompt>cap-pos || (unsigned)max_new>cap-pos-(unsigned)n_prompt)
        return -1;
    for(int i=0;i<n_prompt;i++)if(prompt_ids[i]<0||(unsigned)prompt_ids[i]>=vocab)return -1;
    if(max_new==0)return 0; /* explicitly non-mutating */
    for(int i=0;i<n_prompt;i++){
        if(!world_guard_ok() || transformer_step(prompt_ids[i])!=0)goto interrupted;
    }
    for(int i=0;i<max_new;i++){
        const float *logits=transformer_logits();
        int best=0;
        for(unsigned v=1;v<vocab;v++)if(logits[v]>logits[best])best=(int)v;
        if(!world_guard_ok() || transformer_step(best)!=0)goto interrupted;
        out_ids[i]=best;
    }
    return max_new;
interrupted:
    /* Caller must ignore all output on negative return. Reset session rather than
       keeping partially evaluated state; no hidden retry on a different prefix. */
    transformer_reset();
    return -2;
}
