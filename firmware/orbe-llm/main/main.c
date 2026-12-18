#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "lang_model.h"
#include "world_guard.h"
#ifdef ORBE_ALGO_PROTOCOL
#include "p4_algo_protocol.h"
#include <string.h>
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
    /* Reference prompt prefix from checked-in transformer_vectors.h.
       Diagnostic token IDs only; no on-device tokenizer or audio claimed. */
    const int prompt[]={527,374,795};
    int out[16];
    while(1){
        if(world_guard_ok()){
            int n=lang_model_generate(prompt,3,out,16);
            if(n<0){ESP_LOGW(TAG,"generation interrupted: %d",n);}
            else {ESP_LOGI(TAG,"generated %d tokens",n);
                for(int i=0;i<n;i++)ESP_LOGI(TAG,"tok=%d",out[i]);}
            lang_model_reset();
        }else ESP_LOGW(TAG,"resources low, skip inference");
        vTaskDelay(pdMS_TO_TICKS(5000));
    }
}
