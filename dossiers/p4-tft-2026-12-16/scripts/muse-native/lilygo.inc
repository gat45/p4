#include "tft.h"
#include "nvs_flash.h"
#define PANEL_W TFT_WIDTH
#define PANEL_H TFT_HEIGHT
#define I2S_MCLK GPIO_NUM_13
#define I2S_BCLK GPIO_NUM_12
#define I2S_WS GPIO_NUM_9
#define I2S_DOUT GPIO_NUM_10
#define I2S_DIN GPIO_NUM_11
#define PA_EN GPIO_NUM_NC
#if CONFIG_HOMEHUB_OTA_ENABLED
#error "DualMesh slot 0 must never become a Muse update target"
#endif
static const char *TAG="lily_orbe";
static i2c_master_bus_handle_t s_i2c;
static esp_lcd_panel_handle_t s_panel;
extern esp_lcd_panel_io_handle_t lily_io(void);
extern i2c_master_bus_handle_t lily_bus(void);
static i2c_master_dev_handle_t tp;
static uint32_t report_addr;
static esp_err_t init(void) {
    gpio_config_t btn={.pin_bit_mask=1ULL<<35,.mode=GPIO_MODE_INPUT,.pull_up_en=GPIO_PULLUP_ENABLE};
    ESP_RETURN_ON_ERROR(gpio_config(&btn),TAG,"BOOT");
    s_panel=tft_init();
    const i2c_master_bus_config_t bus={.i2c_port=I2C_NUM_1,.sda_io_num=20,.scl_io_num=21,
        .clk_source=I2C_CLK_SRC_DEFAULT,.glitch_ignore_cnt=7,.flags.enable_internal_pullup=true};
    return i2c_new_master_bus(&bus,&s_i2c);
}
// HI8561 memory map from LilyGO hi8561_touch. Two lanes, 540 x 1168 native portrait.
static bool read_at(uint32_t addr,uint8_t *data,size_t n) {
    uint8_t cmd[]={0xf3,addr>>24,addr>>16,addr>>8,addr,3};
    return i2c_master_transmit_receive(tp,cmd,sizeof(cmd),data,n,25)==ESP_OK;
}
static bool touch_ready(void) {
    i2c_device_config_t cfg={.device_address=0x68,.scl_speed_hz=100000};
    if(i2c_master_bus_add_device(lily_bus(),&cfg,&tp)!=ESP_OK) return false;
    uint8_t desc[48];
    if(!read_at(0x200110d0,desc,sizeof desc)) return false;
    memcpy(&report_addr,desc+8,4);
    return report_addr>=0x20011000 && report_addr<=0x20011ff8;
}
static void touch_read(lv_indev_t *dev,lv_indev_data_t *out) {
    (void)dev;
    uint8_t r[8];
    out->state=LV_INDEV_STATE_RELEASED;
    if(!read_at(report_addr,r,sizeof r) || !r[0] || r[0]>10) return;
    unsigned x=r[3]*256u+r[4], y=r[5]*256u+r[6];
    if(x>=PANEL_W || y>=PANEL_H) return;
    out->point.x=x; out->point.y=y;
    out->state=LV_INDEV_STATE_PRESSED;
}
