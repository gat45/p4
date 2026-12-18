#include "orbe_tts.h"
#include <stdint.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "picotts.h"
#ifdef ORBE_TTS_I2S
#include "orbe_audio_out.h"
#endif

static const char *TAG = "orbe_tts";

static SemaphoreHandle_t s_idle;
static volatile uint32_t s_blocks;
static volatile uint32_t s_samples;
static volatile uint32_t s_nonzero;
static volatile uint32_t s_peak;
static volatile uint64_t s_abs_sum;
static volatile bool s_error;
#ifdef ORBE_TTS_I2S
static bool s_audio_ok;
static volatile uint32_t s_audio_rejected;
#endif

static void on_samples(int16_t *buf, unsigned count)
{
    s_blocks++;
    for (unsigned i = 0; i < count; i++) {
        int32_t v = buf[i];
        int32_t a = v < 0 ? -v : v;
        if (a != 0) {
            s_nonzero++;
        }
        if ((uint32_t)a > s_peak) {
            s_peak = (uint32_t)a;
        }
        s_abs_sum += (uint32_t)a;
    }
    s_samples += count;
#ifdef ORBE_TTS_I2S
    if (s_audio_ok && !orbe_audio_out_write(buf, count)) {
        s_audio_rejected += count;
    }
#endif
}

static void on_idle(void)
{
    if (s_idle) {
        xSemaphoreGive(s_idle);
    }
}

static void on_error(void)
{
    s_error = true;
    if (s_idle) {
        xSemaphoreGive(s_idle);
    }
}

bool orbe_tts_init(void)
{
    if (s_idle) {
        return true;
    }
    s_idle = xSemaphoreCreateBinary();
    if (!s_idle) {
        ESP_LOGE(TAG, "no semaphore");
        return false;
    }
    if (!picotts_init(5, on_samples, -1)) {
        ESP_LOGE(TAG, "picotts_init failed");
        vSemaphoreDelete(s_idle);
        s_idle = NULL;
        return false;
    }
    picotts_set_idle_notify(on_idle);
    picotts_set_error_notify(on_error);
#ifdef ORBE_TTS_I2S
    /* Sortie haut-parleur optionnelle : si le codec manque, on garde le
       diagnostic PCM (les échantillons sont comptés puis jetés). */
    s_audio_ok = orbe_audio_out_init();
    s_audio_rejected = 0;
#endif
    ESP_LOGI(TAG, "PicoTTS fr-FR initialized");
    return true;
}

bool orbe_tts_speak(const char *text)
{
    if (!s_idle || text == NULL) {
        return false;
    }
    size_t len = strlen(text);
    if (len == 0 || len + 1 > CONFIG_PICOTTS_INPUT_QUEUE_SIZE) {
        ESP_LOGE(TAG, "text length %u out of range", (unsigned)len);
        return false;
    }
    s_blocks = 0;
    s_samples = 0;
    s_nonzero = 0;
    s_peak = 0;
    s_abs_sum = 0;
    s_error = false;
    /* Un idle d'initialisation a pu être émis avant l'ajout du texte. */
    xSemaphoreTake(s_idle, 0);

    TickType_t start = xTaskGetTickCount();
    TickType_t deadline = start + pdMS_TO_TICKS(60000);
    picotts_add(text, (unsigned)len + 1);

    bool done = false;
    while (1) {
        TickType_t now = xTaskGetTickCount();
        if ((int32_t)(deadline - now) <= 0) {
            break;
        }
        if (xSemaphoreTake(s_idle, deadline - now) != pdTRUE) {
            break;
        }
        __sync_synchronize();
        if (s_error) {
            break;
        }
        if (s_samples > 0) {
            done = true;
            break;
        }
        /* Idle reçu avant tout son : attendre la fin réelle. */
    }
    unsigned ms = (unsigned)((xTaskGetTickCount() - start) * 1000u / configTICK_RATE_HZ);
    unsigned mean_abs = s_samples ? (unsigned)(s_abs_sum / s_samples) : 0;
    if (done && !s_error) {
        ESP_LOGI(TAG, "pcm ok: blocks=%u samples=%u ms=%u peak=%u mean_abs=%u nonzero=%u",
                 (unsigned)s_blocks, (unsigned)s_samples, ms,
                 (unsigned)s_peak, mean_abs, (unsigned)s_nonzero);
#ifdef ORBE_TTS_I2S
        ESP_LOGI(TAG, "i2s out: %s rejected=%u", s_audio_ok ? "on" : "off",
                 (unsigned)s_audio_rejected);
#endif
        return true;
    }
    ESP_LOGE(TAG, "pcm failed: blocks=%u samples=%u ms=%u err=%d",
             (unsigned)s_blocks, (unsigned)s_samples, ms, (int)s_error);
    return false;
}

void orbe_tts_shutdown(void)
{
    if (!s_idle) {
        return;
    }
    picotts_shutdown();
#ifdef ORBE_TTS_I2S
    if (s_audio_ok) {
        s_audio_ok = false;
        orbe_audio_out_shutdown();
    }
#endif
    vSemaphoreDelete(s_idle);
    s_idle = NULL;
}
