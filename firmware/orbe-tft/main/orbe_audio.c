// LilyGO T-Display P4 v1, ES8311 + NS4150B. Local and Muse push-to-talk.
#include "orbe_audio.h"
#include <math.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_rom_crc.h"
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
            float v=pcm ? (k<count ? pcm[k]*gain : 0.f) : 3900.f*sinf(6.2831853f*(k<3200 ? 523.f : 784.f)*k/RATE);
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


// Only an explicit host lease plus physical BOOT hold can send microphone PCM.
// A probe always uses a locally generated tone, even while the button is down.
static bool bridge;
static int64_t armed_until;
static bool poll_bridge(void) {
    if (!bridge) return false;
    static uint32_t cmd;
    uint8_t c;
    for (int i=0;i<64 && uart_read_bytes(UART_NUM_0,&c,1,0)==1;i++) {
        cmd=(cmd<<8)|c;
        if(cmd==0x4d553121) armed_until=esp_timer_get_time()+3500000; // MU1!
        if(cmd==0x4d55313f) { armed_until=0; return true; } // MU1?
    }
    return false;
}
static bool receive(void *dst,size_t n,int64_t deadline) {
    size_t done=0;
    while(done<n && esp_timer_get_time()<deadline) {
        int got=uart_read_bytes(UART_NUM_0,(uint8_t*)dst+done,
                                n-done>1024?1024:n-done,pdMS_TO_TICKS(100));
        if(got<0) return false;
        done+=got;
    }
    return done==n;
}
static esp_err_t exchange(int16_t *pcm,int n,bool probe) {
    level(AUDIO_WAIT,9000);
    armed_until=0;
    uart_flush_input(UART_NUM_0);
    uint32_t id=(uint32_t)esp_timer_get_time();
    uint32_t hdr[]={probe?0x54534554:0x3143494d,id,n*2,
                    esp_rom_crc32_le(0,(uint8_t*)pcm,n*2)};
    // Let in-flight periodic console messages finish before the binary packet.
    vTaskDelay(pdMS_TO_TICKS(30));
    if(uart_write_bytes(UART_NUM_0,hdr,sizeof hdr)!=sizeof hdr ||
       uart_write_bytes(UART_NUM_0,pcm,n*2)!=n*2) return ESP_FAIL;
    int64_t deadline=esp_timer_get_time()+60000000;
    uint32_t magic=0;
    uint8_t byte;
    do {
        if(!receive(&byte,1,deadline)) return ESP_ERR_TIMEOUT;
        magic=(magic>>8)|((uint32_t)byte<<24);
    } while(magic!=0x32505352); // RSP2
    uint32_t reply[3];
    if(!receive(reply,sizeof reply,deadline)) return ESP_ERR_TIMEOUT;
    unsigned bytes=reply[1];
    if(reply[0]!=id || !bytes || bytes%2 || bytes>RATE*2*30) return ESP_ERR_INVALID_RESPONSE;
    int16_t *voice=heap_caps_malloc(bytes,MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
    if(!voice) return ESP_ERR_NO_MEM;
    esp_err_t err=ESP_ERR_TIMEOUT;
    // Credit one packet smaller than the hardware FIFO at a time.
    unsigned pos=0;
    deadline=esp_timer_get_time()+120000000;
    while(pos<bytes && esp_timer_get_time()<deadline) {
        unsigned chunk=bytes-pos>96?96:bytes-pos;
        if(uart_write_bytes(UART_NUM_0,"+",1)!=1 ||
           !receive((uint8_t*)voice+pos,chunk,esp_timer_get_time()+2000000)) break;
        pos+=chunk;
    }
    if(pos==bytes) {
        err=esp_rom_crc32_le(0,(uint8_t*)voice,bytes)==reply[2] ?
            play(voice,bytes/2,1) : ESP_ERR_INVALID_CRC;
    }
    for(unsigned i=0;i<bytes/2;i++) ((volatile int16_t*)voice)[i]=0;
    free(voice);
    ESP_LOGI(TAG,"Muse %s reply_samples=%u %s",probe?"probe":"voice",bytes/2,esp_err_to_name(err));
    return err;
}

static esp_err_t capture(int16_t *pcm,bool online) {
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
    float gain=fminf(6,14000.f/peak);
    if(!online) return play(pcm,n,gain);
    for(int i=0;i<n;i++) pcm[i]=(int16_t)(pcm[i]*gain);
    return exchange(pcm,n,false);
}

static void audio_worker(void *arg) {
    if(setup()!=ESP_OK) {
        ESP_LOGE(TAG,"audio unavailable, display continues");
        vTaskDelete(NULL);
        return;
    }
    uart_wait_tx_idle_polling(UART_NUM_0);
    bridge=uart_driver_install(UART_NUM_0,16384,0,0,NULL,0)==ESP_OK &&
           uart_set_baudrate(UART_NUM_0,460800)==ESP_OK &&
           uart_set_rx_full_threshold(UART_NUM_0,32)==ESP_OK;
    ESP_LOGI(TAG,"Muse USB bridge=%d",bridge);
    ESP_LOGI(TAG,"ready 16kHz, tap BOOT for tones, hold for mic");
    for(;;) {
        while(!gpio_get_level(BUTTON)) vTaskDelay(pdMS_TO_TICKS(20));
        bool probe=false;
        while(gpio_get_level(BUTTON)) {
            if(poll_bridge()) {probe=true;break;}
            vTaskDelay(pdMS_TO_TICKS(20));
        }
        bool online=esp_timer_get_time()<armed_until;
        int64_t start=esp_timer_get_time();
        if(!probe) do {vTaskDelay(pdMS_TO_TICKS(10));}
        while(!gpio_get_level(BUTTON) && esp_timer_get_time()-start<350000);
        if(!probe && esp_timer_get_time()-start<30000) continue;
        esp_err_t result=ESP_ERR_NO_MEM;
        if(!probe && gpio_get_level(BUTTON)) result=play(NULL,6400,1);
        else {
            int16_t *pcm=heap_caps_malloc(LIMIT*sizeof(*pcm),MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT);
            if(pcm) {
                if(probe) {
                    for(int i=0;i<4800;i++) pcm[i]=(int16_t)(1400*sinf(6.2831853f*440*i/RATE));
                    result=exchange(pcm,4800,true);
                } else result=capture(pcm,online);
                for (int i=0;i<LIMIT;++i) ((volatile int16_t *)pcm)[i]=0;
                free(pcm);
            }
        }
        reg(0x31,0x60);
        reg(0x0e,0x72);
        memset(block,0,sizeof(block));
        if(result!=ESP_OK) {
            level(AUDIO_ERROR,14000);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
        level(AUDIO_IDLE,0);
        ESP_LOGI(TAG,"test done %s",esp_err_to_name(result));
        vTaskDelay(pdMS_TO_TICKS(150));
    }
}
void orbe_audio_start(void) {
    if(xTaskCreate(audio_worker,"orbe_audio",5120,NULL,4,NULL)!=pdPASS)
        ESP_LOGE(TAG,"audio task allocation failed");
}
