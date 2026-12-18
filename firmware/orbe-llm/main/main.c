#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "lang_model.h"
#include "world_guard.h"
#ifdef ORBE_AGENT_TOOLS
#include "agent_tools.h"
#endif
#ifdef ORBE_ALGO_PROTOCOL
#include "p4_algo_protocol.h"
#include <string.h>
#endif
#include "orbe_bpe.h"
#ifdef ORBE_ENGRAM
#include "orbe_engram.h"
#endif
#ifdef ORBE_MINGRU
#include "orbe_mingru.h"
#include "esp_timer.h"
#endif
#ifdef ORBE_TTS
#include "orbe_text.h"
#include "orbe_tts.h"
#endif
static const char *TAG="lang_main";
#ifdef ORBE_MINGRU
/* Sonde minGRU : 3 tokens du prompt + 61 tokens gloutons, 64 pas au total. */
#define MINGRU_PROBE_GEN 61
static int mingru_probe(int int8, int out[MINGRU_PROBE_GEN], float *final_logits, int64_t *us) {
    if(orbe_mingru_init()!=0)return -1;
    orbe_mingru_set_int8(int8);
    static const int mq[3]={527,374,795};
    int ok=1;
    int64_t t0=esp_timer_get_time();
    for(int i=0;i<3;i++)if(orbe_mingru_step(mq[i])!=0)ok=0;
    for(int i=0;i<MINGRU_PROBE_GEN;i++){
        const float*lg=orbe_mingru_logits();
        int best=0;
        for(unsigned v=1;v<orbe_mingru_vocab_size();v++)if(lg[v]>lg[best])best=(int)v;
        out[i]=best;
        if(orbe_mingru_step(best)!=0)ok=0;
    }
    *us=esp_timer_get_time()-t0;
    if(final_logits)for(unsigned v=0;v<orbe_mingru_vocab_size();v++)final_logits[v]=orbe_mingru_logits()[v];
    return ok?0:-1;
}
#endif
void app_main(void) {
#ifdef ORBE_ALGO_PROTOCOL
    /* Opt-in diagnostic. Never route arbitrary text or auto-execute model suggestions. */
    const char command[]="m4: moins 1,2?";
    int result=-1;
    if(p4_algo_execute(command,strlen(command),&result)!=0||result!=3){
        ESP_LOGE(TAG,"ALGO diagnostic failed");return;
    }
    ESP_LOGI(TAG,"ALGO diagnostic passed");
#endif
    /* Encodeur BPE 1024 (texte -> IDs), contrôle aller simple. */
    {
        static const char probe[]="Le petit chat";
        static const int expect[3]={527,374,795};
        int ids[16];
        size_t nb=orbe_encode(probe,sizeof probe-1,ids,16);
        if(nb==3&&ids[0]==expect[0]&&ids[1]==expect[1]&&ids[2]==expect[2])
            ESP_LOGI(TAG,"bpe encode: ok");
        else ESP_LOGE(TAG,"bpe encode: failed");
    }
#ifdef ORBE_ENGRAM
    ESP_LOGI(TAG,"engram: d=%u vocab=%u",orbe_engram_dim(),orbe_engram_vocab());
#endif
#ifdef ORBE_MINGRU
    /* Diagnostic minGRU borné d224 : chemin flottant vs int8 + accumulate int32. */
    if(orbe_mingru_init()==0){
        static float ref_logits[1024];
        static int of[MINGRU_PROBE_GEN],oi[MINGRU_PROBE_GEN];
        int64_t tf=0,ti=0;
        int rf=mingru_probe(0,of,ref_logits,&tf);
        int ri=mingru_probe(1,oi,NULL,&ti);
        if(rf==0&&ri==0){
            int same=1;
            for(int i=0;i<MINGRU_PROBE_GEN;i++)if(of[i]!=oi[i])same=0;
            const float*lg=orbe_mingru_logits();
            float maxd=0.0f;
            for(unsigned v=0;v<orbe_mingru_vocab_size();v++){
                float d=lg[v]-ref_logits[v];
                if(d<0.0f)d=-d;
                if(d>maxd)maxd=d;
            }
            ESP_LOGI(TAG,"mingru float: ok steps=64 us=%lld tok0=%d tok1=%d tok2=%d",
                     (long long)tf,of[0],of[1],of[2]);
            ESP_LOGI(TAG,"mingru int8: ok steps=64 us=%lld same=%d maxd=%.5g tok0=%d tok1=%d tok2=%d",
                     (long long)ti,same,maxd,oi[0],oi[1],oi[2]);
        }else ESP_LOGE(TAG,"mingru: failed float=%d int8=%d",rf,ri);
    }else ESP_LOGE(TAG,"mingru init failed");
#endif
    if(lang_model_init()!=ESP_OK){ESP_LOGE(TAG,"PSRAM allocation failed");return;}
#ifdef ORBE_AGENT_TOOLS
    /* Diagnostic du registre d'outils en lecture seule, aucun I/O ni modele.
       neuron_status n'est pas expose ici (0/0) faute d'etat neuronal en firmware. */
    orbe_tool_snapshot snap={
        (uint32_t)heap_caps_get_free_size(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT),
        131072u, /* reserve PSRAM alignee sur world_guard */
        0u,0u,false};
    orbe_tool_call calls[2]={{1u,ORBE_TOOL_RESOURCE_STATUS,0u},{2u,ORBE_TOOL_MEMORY_FIT,131072u}};
    orbe_tool_result res[2];
    if(orbe_tools_run(calls,2,&snap,res,2)!=0)ESP_LOGE(TAG,"agent tools diagnostic failed");
    else ESP_LOGI(TAG,"agent tools: free=%u reserve=%u fit131072=%d",
                  (unsigned)res[0].available,(unsigned)snap.ram_reserve,(int)res[1].fits);
#endif
    /* Reference prompt prefix from checked-in transformer_vectors.h.
       Diagnostic token IDs only; no on-device tokenizer or audio claimed. */
    const int prompt[]={527,374,795};
    int out[16];
    while(1){
        if(world_guard_ok()){
            int n=lang_model_generate(prompt,3,out,16);
            if(n<0){ESP_LOGW(TAG,"generation interrupted: %d",n);}
            else {ESP_LOGI(TAG,"generated %d tokens",n);
                for(int i=0;i<n;i++)ESP_LOGI(TAG,"tok=%d",out[i]);
#ifdef ORBE_TTS
                /* Diagnostic unique : décode le prompt + la suite, puis synthétise
                   en PCM 16 kHz sans haut-parleur (pas d'I2S dans l'émulateur). */
                static bool tts_done=false;
                if(!tts_done){
                    int all[19];
                    char text[256];
                    if(n>16)n=16;
                    for(int i=0;i<3;i++)all[i]=prompt[i];
                    for(int i=0;i<n;i++)all[3+i]=out[i];
                    if(orbe_detokenize(all,n+3,text,sizeof text)==(size_t)-1)
                        ESP_LOGE(TAG,"detokenize failed");
                    else{
                        ESP_LOGI(TAG,"text: %s",text);
                        if(orbe_tts_init()){
                            bool ok=orbe_tts_speak(text);
                            orbe_tts_shutdown();
                            if(ok)ESP_LOGI(TAG,"tts: ok");
                            else ESP_LOGE(TAG,"tts: failed");
                        }else ESP_LOGE(TAG,"tts init failed");
                    }
                    tts_done=true;
                }
#endif
            }
            lang_model_reset();
        }else ESP_LOGW(TAG,"resources low, skip inference");
        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}
