#include "tft.h"
#include "hi8561_driver.h"
#include "driver/i2c_master.h"
#include "driver/gpio.h"
#include "driver/ledc.h"
#include "esp_ldo_regulator.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_lcd_panel_io.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static void xl_update(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t mask, uint8_t bits)
{
    uint8_t old;
    ESP_ERROR_CHECK(i2c_master_transmit_receive(dev, &reg, 1, &old, 1, 100));
    uint8_t data[] = {reg, static_cast<uint8_t>((old & ~mask) | bits)};
    ESP_ERROR_CHECK(i2c_master_transmit(dev, data, sizeof(data), 100));
}

esp_lcd_panel_handle_t tft_init(void)
{
    i2c_master_bus_handle_t i2c;
    const i2c_master_bus_config_t bus = {
        .i2c_port = I2C_NUM_0, .sda_io_num = GPIO_NUM_7, .scl_io_num = GPIO_NUM_8,
        .clk_source = I2C_CLK_SRC_DEFAULT, .glitch_ignore_cnt = 7,
        .flags = {.enable_internal_pullup = true},
    };
    ESP_ERROR_CHECK(i2c_new_master_bus(&bus, &i2c));
    i2c_master_dev_handle_t power;
    const i2c_device_config_t xl = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7, .device_address = 0x20, .scl_speed_hz = 100000,
    };
    ESP_ERROR_CHECK(i2c_master_bus_add_device(i2c, &xl, &power));

    // XL9535 bank 0. LilyGO 3V3 enable is active low, 5V enable is active high.
    const uint8_t rail = 1u << 0, boost = 1u << 6, reset = 1u << 2;
    xl_update(power, 2, rail | boost | reset, boost | reset);
    xl_update(power, 6, rail | boost | reset, 0);
    vTaskDelay(pdMS_TO_TICKS(20));
    xl_update(power, 2, reset, 0);
    vTaskDelay(pdMS_TO_TICKS(20));
    xl_update(power, 2, reset, reset);
    vTaskDelay(pdMS_TO_TICKS(120));

    static esp_ldo_channel_handle_t phy;
    const esp_ldo_channel_config_t ldo = {.chan_id = 3, .voltage_mv = 1800};
    ESP_ERROR_CHECK(esp_ldo_acquire_channel(&ldo, &phy));
    esp_lcd_dsi_bus_handle_t dsi;
    const esp_lcd_dsi_bus_config_t dsi_cfg = {
        .bus_id = 0, .num_data_lanes = 2,
        .phy_clk_src = MIPI_DSI_PHY_CLK_SRC_DEFAULT, .lane_bit_rate_mbps = 1000,
    };
    ESP_ERROR_CHECK(esp_lcd_new_dsi_bus(&dsi_cfg, &dsi));
    const esp_lcd_dbi_io_config_t dbi = {.virtual_channel = 0, .lcd_cmd_bits = 8, .lcd_param_bits = 8};
    esp_lcd_panel_io_handle_t io;
    ESP_ERROR_CHECK(esp_lcd_new_panel_io_dbi(dsi, &dbi, &io));
    const esp_lcd_dpi_panel_config_t dpi = {
        .virtual_channel = 0, .dpi_clk_src = MIPI_DSI_DPI_CLK_SRC_DEFAULT,
        .dpi_clock_freq_mhz = 60, .pixel_format = LCD_COLOR_PIXEL_FORMAT_RGB565, .num_fbs = 1,
        .video_timing = {
            .h_size = TFT_WIDTH, .v_size = TFT_HEIGHT,
            .hsync_pulse_width = 28, .hsync_back_porch = 26, .hsync_front_porch = 20,
            .vsync_pulse_width = 2, .vsync_back_porch = 22, .vsync_front_porch = 200,
        },
    };
    hi8561_vendor_config_t vendor = {.mipi_config = {.dsi_bus = dsi, .dpi_config = &dpi}};
    const esp_lcd_panel_dev_config_t panel_config = {
        .reset_gpio_num = -1, .rgb_ele_order = LCD_RGB_ELEMENT_ORDER_RGB,
        .bits_per_pixel = 16, .vendor_config = &vendor,
    };
    esp_lcd_panel_handle_t panel;
    ESP_ERROR_CHECK(esp_lcd_new_panel_hi8561(io, &panel_config, &panel));
    ESP_ERROR_CHECK(esp_lcd_panel_init(panel));
    ESP_ERROR_CHECK(esp_lcd_panel_disp_on_off(panel, true));

    const ledc_timer_config_t timer = {
        .speed_mode = LEDC_LOW_SPEED_MODE, .duty_resolution = LEDC_TIMER_8_BIT,
        .timer_num = LEDC_TIMER_0, .freq_hz = 2000, .clk_cfg = LEDC_AUTO_CLK,
    };
    ESP_ERROR_CHECK(ledc_timer_config(&timer));
    const ledc_channel_config_t backlight = {
        .gpio_num = 51, .speed_mode = LEDC_LOW_SPEED_MODE,
        .channel = LEDC_CHANNEL_0, .timer_sel = LEDC_TIMER_0, .duty = 100,
    };
    ESP_ERROR_CHECK(ledc_channel_config(&backlight));
    return panel;
}
