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
#include "orbe_text.h"
#include "transformer_step.h"
#ifdef ESP_PLATFORM
#include "driver/uart.h"
#endif
#ifdef ORBE_ENGRAM
#include "orbe_engram.h"
#endif
#ifdef ORBE_MINGRU
#include "orbe_mingru.h"
#include "esp_timer.h"
#endif
#ifdef ORBE_TTS
#include "orbe_tts.h"
#endif
#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

static const char *TAG="lang_main";

#define CONV_CAP 64
#define GEN_MAX 16

static int s_conv[CONV_CAP];
static unsigned s_nconv;
static unsigned s_turn;

#ifdef ESP_PLATFORM
static bool s_uart_ready;
#endif

#ifdef ORBE_TTS
static bool has_text(const char *s)
{
    if(s==NULL)return false;
    for(; *s; s++){
        const unsigned char c=(unsigned char)*s;
        if((c>='a'&&c<='z')||(c>='A'&&c<='Z')||(c>='0'&&c<='9')||c>=0xC3)return true;
    }
    return false;
}
#endif

static uint32_t xorshift32(uint32_t *s)
{
    uint32_t x=*s;
    x^=x<<13; x^=x>>17; x^=x<<5;
    if(x==0)x=0x1234567u;
    *s=x;
    return x;
}

/* Glouton si temp <= 0 ou topk <= 1, sinon softmax sur les top-k logits. */
static int pick_token(const float *lg,unsigned vocab,float temp,int topk,uint32_t *rng)
{
    int best=0;
    for(unsigned v=1;v<vocab;v++)if(lg[v]>lg[best])best=(int)v;
    if(temp<=0.0f||topk<=1)return best;
    if(topk>(int)vocab)topk=(int)vocab;
    if(topk>32)topk=32;
    int idx[32]; float val[32]; int n=0;
    for(unsigned v=0;v<vocab;v++){
        float x=lg[v]; int j;
        if(n<topk){ j=n++; }
        else if(x<=val[n-1]){ continue; }
        else { j=n-1; }
        while(j>0&&val[j-1]<x){ val[j]=val[j-1]; idx[j]=idx[j-1]; j--; }
        val[j]=x; idx[j]=(int)v;
    }
    float p[32]; double sum=0.0;
    const float mx=val[0];
    for(int k=0;k<n;k++){ p[k]=expf((val[k]-mx)/temp); sum+=p[k]; }
    const float r=((float)(xorshift32(rng)>>8)/16777216.0f)*(float)sum;
    float acc=0.0f;
    for(int k=0;k<n;k++){ acc+=p[k]; if(r<=acc)return idx[k]; }
    return idx[n-1];
}

#ifdef ORBE_TTS
static bool s_tts_ready;
static bool speak_chunk(const char *chunk)
{
    if(chunk==NULL||chunk[0]=='\0')return true;
    if(!s_tts_ready){
        s_tts_ready=orbe_tts_init();
        if(!s_tts_ready){ ESP_LOGE(TAG,"tts init failed"); return false; }
    }
    ESP_LOGI(TAG,"tts chunk: %s",chunk);
    return orbe_tts_speak(chunk);
}
#endif

static void speak_or_log_final(int ok_chunks,int fail_chunks)
{
#ifdef ORBE_TTS
    if(ok_chunks+fail_chunks>0){
        if(fail_chunks==0)ESP_LOGI(TAG,"tts: ok chunks=%d",ok_chunks);
        else ESP_LOGE(TAG,"tts: failed chunks=%d fail=%d",ok_chunks,fail_chunks);
    }
#else
    (void)ok_chunks; (void)fail_chunks;
#endif
}

/* Un tour de conversation : encode le texte, garde le contexte tant qu'il
 * tient dans 64 tokens, génère 16 tokens, et synthétise chaque phrase dès
 * qu'une ponctuation de fin apparaît (streaming par phrase). */
static int run_transformer_turn(const char *text,float temp,int topk,uint32_t seed)
{
    s_turn++;
    int prompt[CONV_CAP];
    size_t np=orbe_encode(text,strlen(text),prompt,sizeof prompt/sizeof prompt[0]);
    if(np==(size_t)-1||np==0){ ESP_LOGW(TAG,"bpe encode failed: %s",text); return -1; }
    unsigned cap=transformer_capacity();
    unsigned pos=transformer_position();
    if(s_nconv!=pos)s_nconv=pos;
    if(pos+(unsigned)np+GEN_MAX>cap){
        ESP_LOGI(TAG,"context full (%u + %u + %d > %u): reset",pos,(unsigned)np,GEN_MAX,cap);
        lang_model_reset();
        s_nconv=0;
    }
    for(size_t i=0;i<np;i++){
        if(!world_guard_ok()||transformer_step(prompt[i])!=0){
            ESP_LOGW(TAG,"prompt step interrupted");
            lang_model_reset(); s_nconv=0; return -1;
        }
        if(s_nconv<CONV_CAP)s_conv[s_nconv]=prompt[i];
        s_nconv++;
    }
    uint32_t rng=seed?seed:1;
    if(temp>0.0f)ESP_LOGI(TAG,"sample: temp=%.2f topk=%d seed=%lu",temp,topk,(unsigned long)rng);
    int out[GEN_MAX];
    int got=0;
    char full[256]; full[0]='\0';
    size_t emitted=0;
    int tts_ok=0,tts_fail=0;
    for(int i=0;i<GEN_MAX;i++){
        const float *lg=transformer_logits();
        int tok=pick_token(lg,transformer_vocab_size(),temp,topk,&rng);
        out[i]=tok; got=i+1;
        ESP_LOGI(TAG,"tok=%d",tok);
        if(!world_guard_ok()||transformer_step(tok)!=0){
            ESP_LOGW(TAG,"generation interrupted");
            lang_model_reset(); s_nconv=0; break;
        }
        if(s_nconv<CONV_CAP)s_conv[s_nconv]=tok;
        s_nconv++;
        if(orbe_detokenize(out,got,full,sizeof full)!=(size_t)-1){
            size_t fl=strlen(full);
            for(size_t k=emitted;k<fl;k++){
                if(full[k]=='.'||full[k]=='!'||full[k]=='?'){
                    size_t end=k+1;
#ifdef ORBE_TTS
                    char chunk[256]; size_t cl=end-emitted;
                    if(cl>=sizeof chunk)cl=sizeof chunk-1;
                    memcpy(chunk,full+emitted,cl); chunk[cl]='\0';
                    if(has_text(chunk)){ if(speak_chunk(chunk))tts_ok++; else tts_fail++; }
#endif
                    emitted=end;
                }
            }
        }
    }
    if(got>0&&orbe_detokenize(out,got,full,sizeof full)!=(size_t)-1){
        ESP_LOGI(TAG,"text: %s",full);
#ifdef ORBE_TTS
        size_t fl=strlen(full);
        if(emitted<fl){
            char chunk[256]; size_t cl=fl-emitted;
            if(cl>=sizeof chunk)cl=sizeof chunk-1;
            memcpy(chunk,full+emitted,cl); chunk[cl]='\0';
            if(has_text(chunk)){ if(speak_chunk(chunk))tts_ok++; else tts_fail++; }
        }
#endif
        speak_or_log_final(tts_ok,tts_fail);
    }else{
        ESP_LOGW(TAG,"detokenize failed");
    }
    ESP_LOGI(TAG,"turn %u done ctx=%u",s_turn,s_nconv);
    return 0;
}

#ifdef ORBE_MINGRU
static int run_mingru_turn(const char *text)
{
    int prompt[CONV_CAP];
    size_t np=orbe_encode(text,strlen(text),prompt,sizeof prompt/sizeof prompt[0]);
    if(np==(size_t)-1||np==0){ ESP_LOGW(TAG,"bpe encode failed: %s",text); return -1; }
    if(orbe_mingru_init()!=0)return -1;
    orbe_mingru_reset();
    orbe_mingru_set_int8(1);
    for(size_t i=0;i<np;i++)if(orbe_mingru_step(prompt[i])!=0)return -1;
    int out[GEN_MAX];
    for(int i=0;i<GEN_MAX;i++){
        const float *lg=orbe_mingru_logits();
        int best=0;
        for(unsigned v=1;v<orbe_mingru_vocab_size();v++)if(lg[v]>lg[best])best=(int)v;
        out[i]=best;
        ESP_LOGI(TAG,"mingru tok=%d",best);
        if(orbe_mingru_step(best)!=0)return -1;
    }
    char full[256];
    if(orbe_detokenize(out,GEN_MAX,full,sizeof full)==(size_t)-1){ESP_LOGW(TAG,"detokenize failed");return -1;}
    ESP_LOGI(TAG,"mingru gen(int8): %s",full);
#ifdef ORBE_TTS
    int tts_ok=speak_chunk(full)?1:0;
    speak_or_log_final(tts_ok,tts_ok?0:1);
#endif
    return 0;
}
#endif

#ifdef ORBE_AGENT_TOOLS
static void log_tools(void)
{
    orbe_tool_snapshot snap={
        (uint32_t)heap_caps_get_free_size(MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT),
        131072u,0u,0u,false};
    orbe_tool_call calls[3]={
        {1u,ORBE_TOOL_RESOURCE_STATUS,0u},
        {2u,ORBE_TOOL_MEMORY_FIT,131072u},
        {3u,ORBE_TOOL_NEURON_STATUS,0u}};
    orbe_tool_result res[3];
    if(orbe_tools_run(calls,3,&snap,res,3)!=0)ESP_LOGE(TAG,"agent tools diagnostic failed");
    else ESP_LOGI(TAG,"tools: free=%u reserve=%u fit=%d neurons=%u/%u audio=%d",
                  (unsigned)res[0].available,(unsigned)snap.ram_reserve,
                  (int)res[1].fits,(unsigned)res[2].active,(unsigned)res[2].total,
                  (int)res[2].audio_active);
}
#endif

#ifdef ESP_PLATFORM
static void handle_line(char *line)
{
    char *s=line;
    while(*s==' '||*s=='\t')s++;
    if(*s=='\0')return;
    ESP_LOGI(TAG,"cmd: %s",s);
    if(strcmp(s,"/reset")==0){
        lang_model_reset(); s_nconv=0;
        ESP_LOGI(TAG,"reset: ctx=0");
        return;
    }
    if(strncmp(s,"/sample ",8)==0){
        float temp=0.8f; int k=20; int used=0;
        char *rest=s+8;
        if(sscanf(rest,"%f %d %n",&temp,&k,&used)==2&&used>0&&rest[used]!='\0'){
            if(temp<0.0f)temp=0.0f;
            run_transformer_turn(rest+used,temp,k,1);
        }else ESP_LOGW(TAG,"usage: /sample <temp> <topk> <texte>");
        return;
    }
#ifdef ORBE_MINGRU
    if(strncmp(s,"/mingru ",8)==0){
        if(s[8]!='\0')run_mingru_turn(s+8);
        else ESP_LOGW(TAG,"usage: /mingru <texte>");
        return;
    }
#endif
#ifdef ORBE_AGENT_TOOLS
    if(strcmp(s,"/tools")==0){ log_tools(); return; }
#endif
    if(strcmp(s,"/help")==0){
        ESP_LOGI(TAG,"commands: <texte> | /reset | /sample <temp> <topk> <texte> | /mingru <texte> | /tools");
        return;
    }
    run_transformer_turn(s,0.0f,0,1);
}

static void console_init(void)
{
    esp_err_t err=uart_driver_install(UART_NUM_0,1024,0,0,NULL,0);
    if(err==ESP_OK)s_uart_ready=true;
    else ESP_LOGW(TAG,"uart console: %s",esp_err_to_name(err));
}

static int console_getc(void)
{
    if(!s_uart_ready)return -1;
    uint8_t c;
    int n=uart_read_bytes(UART_NUM_0,&c,1,0);
    return n==1?(int)c:-1;
}
#endif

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
#ifdef ESP_PLATFORM
    console_init();
#endif
    /* Tour initial fixe, puis console UART : texte libre, /sample, multi-tours. */
    run_transformer_turn("Le petit chat",0.0f,0,1);
#ifdef ESP_PLATFORM
    char line[128]; size_t len=0;
    bool prompt_shown=false;
    while(1){
        if(!prompt_shown){
            ESP_LOGI(TAG,"prompt> ");
            prompt_shown=true;
        }
        int c=console_getc();
        if(c<0){ vTaskDelay(pdMS_TO_TICKS(20)); continue; }
        if(c=='\r')continue;
        if(c=='\n'){
            line[len]='\0';
            if(len>0){ handle_line(line); len=0; prompt_shown=false; }
            continue;
        }
        if(c==8||c==127){ if(len>0)len--; continue; }
        if(len+1<sizeof line)line[len++]=(char)c;
    }
#endif
}
