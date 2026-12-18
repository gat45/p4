#include "orbe_audio_out.h"
#include <string.h>
#include "esp_err.h"
#include "esp_log.h"
#include "driver/i2c_master.h"
#include "driver/i2s_std.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static const char *TAG = "orbe_audio";

/* LilyGO T-Display P4 rev 1.0 (t_display_p4_config.h du dépôt LilyGO). */
#define PIN_I2C_AUDIO_SDA 20 /* IIC_2_SDA, ES8311 */
#define PIN_I2C_AUDIO_SCL 21 /* IIC_2_SCL, ES8311 */
#define PIN_I2C_PWR_SDA   7  /* IIC_1_SDA, XL9535 */
#define PIN_I2C_PWR_SCL   8  /* IIC_1_SCL, XL9535 */
#define ES8311_ADDR       0x18
#define XL9535_ADDR       0x20
#define PIN_I2S_MCLK      13
#define PIN_I2S_BCLK      12
#define PIN_I2S_WS        9
#define PIN_I2S_DOUT      10
#define AUDIO_RATE_HZ     16000
#define ES8311_DAC_VOLUME 0xC0
#define I2C_TIMEOUT_MS    100
#define CHUNK_MONO_MAX    128

static i2c_master_bus_handle_t s_bus;
static i2c_master_dev_handle_t s_codec;
static i2s_chan_handle_t s_tx;
static bool s_ready;
static uint32_t s_write_errors;

static esp_err_t codec_write(uint8_t reg, uint8_t val)
{
    uint8_t buf[2] = {reg, val};
    return i2c_master_transmit(s_codec, buf, sizeof(buf), I2C_TIMEOUT_MS);
}

static esp_err_t codec_read(uint8_t reg, uint8_t *val)
{
    return i2c_master_transmit_receive(s_codec, &reg, 1, val, 1, I2C_TIMEOUT_MS);
}

/* Écrit un registre de l'expandeur XL9535. */
static esp_err_t xl_write(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t val)
{
    uint8_t buf[2] = {reg, val};
    return i2c_master_transmit(dev, buf, sizeof(buf), I2C_TIMEOUT_MS);
}

static esp_err_t xl_read(i2c_master_dev_handle_t dev, uint8_t reg, uint8_t *val)
{
    return i2c_master_transmit_receive(dev, &reg, 1, val, 1, I2C_TIMEOUT_MS);
}

/* Active l'alimentation 5 V (IO6) et met IO0 à bas niveau comme l'exemple
 * LilyGO. Sans expandeur (émulateur), on continue sans erreur bloquante. */
static void board_power_up(void)
{
    i2c_master_bus_handle_t bus = NULL;
    i2c_master_dev_handle_t xl = NULL;
    i2c_master_bus_config_t bcfg = {
        .i2c_port = I2C_NUM_1,
        .sda_io_num = PIN_I2C_PWR_SDA,
        .scl_io_num = PIN_I2C_PWR_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    if (i2c_new_master_bus(&bcfg, &bus) != ESP_OK) {
        ESP_LOGW(TAG, "XL9535 bus unavailable");
        return;
    }
    i2c_device_config_t dcfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = XL9535_ADDR,
        .scl_speed_hz = 100000,
    };
    if (i2c_master_bus_add_device(bus, &dcfg, &xl) != ESP_OK) {
        ESP_LOGW(TAG, "XL9535 device unavailable");
        i2c_del_master_bus(bus);
        return;
    }
    uint8_t cfg = 0, out = 0xFF;
    if (xl_read(xl, 0x06, &cfg) != ESP_OK) {
        ESP_LOGW(TAG, "XL9535 not present; power rails unchanged");
        goto done;
    }
    /* Port 0 en sortie, puis IO6 = 5V on, IO0 = 3.3V comme l'exemple LilyGO. */
    xl_write(xl, 0x06, 0x00);
    xl_read(xl, 0x02, &out);
    out = (uint8_t)((out | (1u << 6)) & ~(1u << 0));
    if (xl_write(xl, 0x02, out) != ESP_OK) {
        ESP_LOGW(TAG, "XL9535 power write failed");
    } else {
        ESP_LOGI(TAG, "XL9535 power enabled (5V on)");
    }
done:
    i2c_master_bus_rm_device(xl);
    i2c_del_master_bus(bus);
}

/* Séquence de registres ES8311 (esclave I2S, MCLK 256x, 16 kHz, 16 bits,
 * DAC seul). Ordre repris de espressif/esp_codec_dev (es8311.c, Apache-2.0). */
static esp_err_t codec_init(void)
{
    uint8_t id0 = 0, id1 = 0, v = 0;
    esp_err_t err;

    /* Reset logiciel, puis lecture de l'ID (attendu 0x83 0x11). */
    codec_write(0x00, 0x1F);
    vTaskDelay(pdMS_TO_TICKS(20));
    codec_write(0x00, 0x00);
    if ((err = codec_read(0xFD, &id0)) != ESP_OK) {
        return err;
    }
    if ((err = codec_read(0xFE, &id1)) != ESP_OK) {
        return err;
    }
    if (id0 != 0x83 || id1 != 0x11) {
        ESP_LOGE(TAG, "ES8311 id mismatch: %02x %02x", id0, id1);
        return ESP_ERR_NOT_FOUND;
    }

    static const uint8_t open_seq[][2] = {
        {0x0D, 0xFA}, {0x44, 0x08}, {0x44, 0x08}, {0x01, 0x30}, {0x02, 0x00},
        {0x03, 0x10}, {0x16, 0x24}, {0x04, 0x10}, {0x05, 0x00}, {0x0B, 0x00},
        {0x0C, 0x00}, {0x10, 0x1F}, {0x11, 0x7F}, {0x00, 0x80}, {0x01, 0x3F},
        {0x13, 0x10}, {0x1B, 0x0A}, {0x1C, 0x6A}, {0x44, 0x58},
    };
    for (size_t i = 0; i < sizeof(open_seq) / sizeof(open_seq[0]); i++) {
        if ((err = codec_write(open_seq[i][0], open_seq[i][1])) != ESP_OK) {
            return err;
        }
    }
    /* SCLK non inversé (bit 5 de 0x06). */
    codec_read(0x06, &v);
    codec_write(0x06, (uint8_t)(v & ~0x20u));

    /* 16 bits par échantillon, format I2S normal (bits 0-1 à 0). */
    codec_read(0x09, &v);
    codec_write(0x09, (uint8_t)((v | 0x0C) & 0xFC));
    codec_read(0x0A, &v);
    codec_write(0x0A, (uint8_t)((v | 0x0C) & 0xFC));

    /* Coefficients 4096000 Hz / 16000 Hz (MCLK = 256 x fs) :
     * pre_div 1, pre_multi x1, adc/dac div 1, fs_mode 0, lrck 0x00FF,
     * bclk_div 4, adc_osr 0x10, dac_osr 0x20. */
    codec_write(0x02, 0x00);
    codec_write(0x05, 0x00);
    codec_read(0x03, &v);
    codec_write(0x03, (uint8_t)((v & 0x80u) | 0x10u));
    codec_read(0x04, &v);
    codec_write(0x04, (uint8_t)((v & 0x80u) | 0x20u));
    codec_read(0x07, &v);
    codec_write(0x07, (uint8_t)(v & 0xC0u));
    codec_write(0x08, 0xFF);
    codec_read(0x06, &v);
    codec_write(0x06, (uint8_t)((v & 0xE0u) | 0x03u));

    /* Démarrage du DAC : 0x00 = 0x80 (esclave), horloge MCLK, power up. */
    static const uint8_t start_seq[][2] = {
        {0x00, 0x80}, {0x01, 0x3F}, {0x17, 0xBF}, {0x0E, 0x02}, {0x12, 0x00},
        {0x14, 0x1A}, {0x0D, 0x01}, {0x15, 0x40}, {0x37, 0x08}, {0x45, 0x00},
    };
    for (size_t i = 0; i < sizeof(start_seq) / sizeof(start_seq[0]); i++) {
        if ((err = codec_write(start_seq[i][0], start_seq[i][1])) != ESP_OK) {
            return err;
        }
    }
    codec_read(0x09, &v);
    codec_write(0x09, (uint8_t)(v & ~0x40u));
    codec_read(0x14, &v);
    codec_write(0x14, (uint8_t)(v & ~0x40u));

    /* Volume et fin du mute. */
    if ((err = codec_write(0x32, ES8311_DAC_VOLUME)) != ESP_OK) {
        return err;
    }
    codec_read(0x31, &v);
    return codec_write(0x31, (uint8_t)(v & 0x9Fu));
}

bool orbe_audio_out_init(void)
{
    if (s_ready) {
        return true;
    }
    board_power_up();

    i2c_master_bus_config_t bcfg = {
        .i2c_port = I2C_NUM_0,
        .sda_io_num = PIN_I2C_AUDIO_SDA,
        .scl_io_num = PIN_I2C_AUDIO_SCL,
        .clk_source = I2C_CLK_SRC_DEFAULT,
        .glitch_ignore_cnt = 7,
        .flags.enable_internal_pullup = true,
    };
    if (i2c_new_master_bus(&bcfg, &s_bus) != ESP_OK) {
        ESP_LOGW(TAG, "codec bus failed");
        s_bus = NULL;
        return false;
    }
    i2c_device_config_t dcfg = {
        .dev_addr_length = I2C_ADDR_BIT_LEN_7,
        .device_address = ES8311_ADDR,
        .scl_speed_hz = 100000,
    };
    if (i2c_master_bus_add_device(s_bus, &dcfg, &s_codec) != ESP_OK) {
        ESP_LOGW(TAG, "codec device failed");
        i2c_del_master_bus(s_bus);
        s_bus = NULL;
        s_codec = NULL;
        return false;
    }

    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    chan_cfg.auto_clear = true;
    if (i2s_new_channel(&chan_cfg, &s_tx, NULL) != ESP_OK) {
        ESP_LOGW(TAG, "i2s channel failed");
        goto fail_codec;
    }
    i2s_std_config_t std_cfg = {
        .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(AUDIO_RATE_HZ),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT,
                                                        I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {
            .mclk = PIN_I2S_MCLK,
            .bclk = PIN_I2S_BCLK,
            .ws = PIN_I2S_WS,
            .dout = PIN_I2S_DOUT,
            .din = I2S_GPIO_UNUSED,
            .invert_flags = {0, 0, 0},
        },
    };
    if (i2s_channel_init_std_mode(s_tx, &std_cfg) != ESP_OK) {
        ESP_LOGW(TAG, "i2s std init failed");
        goto fail_i2s;
    }
    if (i2s_channel_enable(s_tx) != ESP_OK) {
        ESP_LOGW(TAG, "i2s enable failed");
        goto fail_i2s;
    }
    esp_err_t err = codec_init();
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "ES8311 init failed: %s", esp_err_to_name(err));
        goto fail_i2s;
    }
    s_write_errors = 0;
    s_ready = true;
    ESP_LOGI(TAG, "ES8311 ready: %u Hz, 16 bits, stereo, i2c=0x%02x", AUDIO_RATE_HZ, ES8311_ADDR);
    return true;

fail_i2s:
    i2s_channel_disable(s_tx);
    i2s_del_channel(s_tx);
    s_tx = NULL;
fail_codec:
    i2c_master_bus_rm_device(s_codec);
    i2c_del_master_bus(s_bus);
    s_codec = NULL;
    s_bus = NULL;
    return false;
}

bool orbe_audio_out_write(const int16_t *mono, size_t count)
{
    if (!s_ready || mono == NULL || count == 0) {
        return false;
    }
    int16_t stereo[CHUNK_MONO_MAX * 2];
    size_t off = 0;
    while (off < count) {
        size_t n = count - off;
        if (n > CHUNK_MONO_MAX) {
            n = CHUNK_MONO_MAX;
        }
        for (size_t i = 0; i < n; i++) {
            stereo[2 * i] = mono[off + i];
            stereo[2 * i + 1] = mono[off + i];
        }
        size_t written = 0;
        esp_err_t err = i2s_channel_write(s_tx, stereo, n * 4, &written, pdMS_TO_TICKS(1000));
        if (err != ESP_OK || written != n * 4) {
            s_write_errors++;
            if (s_write_errors == 1 || (s_write_errors % 100) == 0) {
                ESP_LOGW(TAG, "i2s write error %s (count=%lu)",
                         esp_err_to_name(err), (unsigned long)s_write_errors);
            }
            return false;
        }
        off += n;
    }
    return true;
}

void orbe_audio_out_shutdown(void)
{
    if (!s_ready) {
        return;
    }
    /* Silence pour vider la file DMA avant d'arrêter le canal. */
    static const int16_t silence[240 * 2];
    for (int i = 0; i < 8; i++) {
        size_t written = 0;
        i2s_channel_write(s_tx, silence, sizeof(silence), &written, pdMS_TO_TICKS(1000));
    }
    s_ready = false;
    i2s_channel_disable(s_tx);
    i2s_del_channel(s_tx);
    s_tx = NULL;
    uint8_t v = 0;
    codec_read(0x31, &v);
    codec_write(0x31, (uint8_t)(v | 0x60u)); /* mute */
    codec_write(0x32, 0x00);
    i2c_master_bus_rm_device(s_codec);
    i2c_del_master_bus(s_bus);
    s_codec = NULL;
    s_bus = NULL;
    ESP_LOGI(TAG, "ES8311 stopped");
}
