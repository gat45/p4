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
#ifdef ORBE_TTS
#include "orbe_text.h"
#include "orbe_tts.h"
#endif
static const char *TAG="lang_main";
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
