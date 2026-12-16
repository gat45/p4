// LilyGO T-Display P4 v1, ES8311 + NS4150B. Local push-to-talk self test.
#include "orbe_audio.h"
#include <math.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/i2c_master.h"
#include "driver/i2s_std.h"
#include "esp_check.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

enum { RATE = 16000, BLOCK = 160, LIMIT = RATE * 3, BUTTON = 35 };
static const char *TAG = "orbe_audio";
static i2s_chan_handle_t tx, rx;
static i2c_master_dev_handle_t codec;
static atomic_uint state;
static int16_t block[BLOCK * 2];

uint32_t orbe_audio_state(void) { return atomic_load(&state); }

static void level(unsigned mode, int peak) {
    atomic_store(&state, (mode << 8) | (unsigned)fminf(255, sqrtf(peak * 2.f)));
}
static esp_err_t reg(uint8_t addr, uint8_t value) {
    uint8_t pair[] = {addr,value};
    return i2c_master_transmit(codec, pair, 2, 100);
}
#define TRY(call) ESP_RETURN_ON_ERROR(call, TAG, #call)
static esp_err_t setup(void) {
    gpio_config_t btn = {.pin_bit_mask = 1ULL << BUTTON, .mode = GPIO_MODE_INPUT,
                         .pull_up_en = GPIO_PULLUP_ENABLE};
    TRY(gpio_config(&btn));
    i2c_master_bus_handle_t bus;
    i2c_master_bus_config_t cfg = {.i2c_port=I2C_NUM_1, .sda_io_num=20, .scl_io_num=21,
        .clk_source=I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt=7, .flags.enable_internal_pullup=true};
    TRY(i2c_new_master_bus(&cfg,&bus));
    TRY(i2c_master_probe(bus,0x18,100));
    i2c_device_config_t dev = {.dev_addr_length=I2C_ADDR_BIT_LEN_7,.device_address=0x18,.scl_speed_hz=50000};
    TRY(i2c_master_bus_add_device(bus,&dev,&codec));
    uint8_t id[2];
    for (uint8_t i=0;i<2;++i) {
        uint8_t r=0xfd+i;
        TRY(i2c_master_transmit_receive(codec,&r,1,id+i,1,100));
    }
    ESP_LOGI(TAG,"ES8311 id=%02x%02x",id[0],id[1]);
    if (id[0]!=0x83 || id[1]!=0x11) return ESP_ERR_NOT_FOUND;
    i2s_chan_config_t chan=I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0,I2S_ROLE_MASTER);
    chan.dma_frame_num=BLOCK;
    chan.auto_clear=true;
    TRY(i2s_new_channel(&chan,&tx,&rx));
    i2s_std_config_t fmt={
        .clk_cfg=I2S_STD_CLK_DEFAULT_CONFIG(RATE),
        .slot_cfg=I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT,I2S_SLOT_MODE_STEREO),
        .gpio_cfg={.mclk=13,.bclk=12,.ws=9,.dout=10,.din=11}
    };
    TRY(i2s_channel_init_std_mode(tx,&fmt));
    TRY(i2s_channel_init_std_mode(rx,&fmt));
    TRY(i2s_channel_enable(tx));
    TRY(reg(0,0x1f));
    vTaskDelay(pdMS_TO_TICKS(20));
    // MCLK 4.096 MHz, 256 fs, 16-bit Philips stereo, slave. Keep ADC off at rest.
    const uint8_t init[][2]={
        {0,0},{0,0x80},{1,0x3f},{2,0},{3,0x10},{4,0x10},{5,0},{6,3},{7,0},{8,0xff},
        {9,0x0c},{10,0x0c},{0x0d,1},{0x0e,0x72},{0x12,0},{0x13,0x10},
        {0x14,0x1a},{0x16,3},{0x17,0xbf},{0x1c,0x6a},{0x37,8},{0x32,0xb4},{0x31,0x60}
    };
    for (unsigned i=0;i<sizeof(init)/sizeof(init[0]);i++) TRY(reg(init[i][0],init[i][1]));
    return ESP_OK;
}

static esp_err_t play(const int16_t *pcm, int count, float gain) {
    TRY(reg(0x31,0));
    for (int base=0;base<count;base+=BLOCK) {
        int peak=0;
        for (int j=0;j<BLOCK;j++) {
            int k=base+j;
            float v=pcm ? pcm[k]*gain : 3900.f*sinf(6.2831853f*(k<3200 ? 523.f : 784.f)*k/RATE);
            int pos=pcm?k:k%3200;
            int remain=pcm?count-k:3200-pos;
            v*=fminf(1, fminf(pos,remain)/240.f);
            int sample=(int)fmaxf(-18000,fminf(18000,v));
            block[2*j]=block[2*j+1]=sample;
            if (abs(sample)>peak) peak=abs(sample);
        }
        level(AUDIO_PLAY,peak);
        size_t bytes=0;
        TRY(i2s_channel_write(tx,block,sizeof(block),&bytes,250));
        if(bytes!=sizeof(block)) return ESP_ERR_INVALID_SIZE;
    }
    vTaskDelay(pdMS_TO_TICKS(85));
    return ESP_OK;
}

static esp_err_t capture(int16_t *pcm) {
    TRY(reg(0x0e,2));
    TRY(i2s_channel_enable(rx));
    int n=0, peak=0;
    esp_err_t err=ESP_OK;
    for (int warm=0; n<LIMIT && !gpio_get_level(BUTTON); warm++) {
        size_t bytes=0;
        err=i2s_channel_read(rx,block,sizeof(block),&bytes,250);
        if(err!=ESP_OK || bytes!=sizeof(block)) {err=ESP_FAIL; break;}
        if(warm<8) continue;
        int local=0;
        for(int j=0;j<BLOCK;j++) {
            int s=block[j*2];
            pcm[n++]=s;
            if(abs(s)>local) local=abs(s);
        }
        if(local>peak) peak=local;
        level(AUDIO_MIC,local);
    }
    esp_err_t stop=i2s_channel_disable(rx);
    TRY(reg(0x0e,0x72));
    ESP_LOGI(TAG,"mic frames=%d peak=%d status=%s",n,peak,esp_err_to_name(err));
    if(stop!=ESP_OK || err!=ESP_OK || n==0 || peak==0) return ESP_FAIL;
    level(AUDIO_IDLE,0);
    while(!gpio_get_level(BUTTON)) vTaskDelay(pdMS_TO_TICKS(20));
    return play(pcm,n,fminf(6,14000.f/peak));
}

static void audio_worker(void *arg) {
    if(setup()!=ESP_OK) {
        ESP_LOGE(TAG,"audio unavailable, display continues");
        vTaskDelete(NULL);
        return;
    }
    ESP_LOGI(TAG,"ready 16kHz, tap BOOT for tones, hold for mic");
    for(;;) {
        while(!gpio_get_level(BUTTON)) vTaskDelay(pdMS_TO_TICKS(20));
        while(gpio_get_level(BUTTON)) vTaskDelay(pdMS_TO_TICKS(20));
        int64_t start=esp_timer_get_time();
        do {vTaskDelay(pdMS_TO_TICKS(10));}
        while(!gpio_get_level(BUTTON) && esp_timer_get_time()-start<350000);
        if(esp_timer_get_time()-start<30000) continue;
        esp_err_t result=ESP_ERR_NO_MEM;
        if(gpio_get_level(BUTTON)) result=play(NULL,6400,1);
        else {
            int16_t *pcm=heap_caps_malloc(LIMIT*sizeof(*pcm),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
            if(pcm) {
                result=capture(pcm);
                for (int i=0;i<LIMIT;++i) ((volatile int16_t *)pcm)[i]=0;
                free(pcm);
            }
        }
        reg(0x31,0x60);
        reg(0x0e,0x72);
        memset(block,0,sizeof(block));
        level(AUDIO_IDLE,0);
        ESP_LOGI(TAG,"test done %s",esp_err_to_name(result));
        vTaskDelay(pdMS_TO_TICKS(150));
    }
}
void orbe_audio_start(void) {
    if(xTaskCreate(audio_worker,"orbe_audio",5120,NULL,4,NULL)!=pdPASS)
        ESP_LOGE(TAG,"audio task allocation failed");
}
