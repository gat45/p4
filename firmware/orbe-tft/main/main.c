#include <inttypes.h>
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "nvs.h"
#include "tft.h"
#include "esp_lcd_mipi_dsi.h"
#include "orbe_audio.h"
#include "orb_flow.h"
#include "orb_memory.h"
#include "orb_world.h"

enum { GRID = 192, IMAGE = 512 };
static const char *TAG = "orbe";
static Orb brain;
static OrbFlow flow;
static OrbWorld world;
static uint16_t grid[GRID * GRID];
static struct {
    float rates[11], potential;
    uint8_t active[200], charge[200];
    unsigned n, pulse;
} view;

static uint16_t rgb565(uint32_t color, float light)
{
    unsigned r = ((color >> 16) & 255) * light;
    unsigned g = ((color >> 8) & 255) * light;
    unsigned b = (color & 255) * light;
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3);
}
#define ORB_RAM
#include "scene.h"

static unsigned snapshot(void)
{
    const OrbNet *net = &brain.net[brain.large];
    const OrbCell *cells = brain.cells + 100 * brain.large;
    view.n = 100 + 100 * brain.large;
    view.pulse = brain.pulse;
    view.potential = 0;
    memcpy(view.rates, net->rates, sizeof(view.rates));
    float x = 0, z = 0;
    unsigned spikes = 0;
    for (unsigned i = 0; i < view.n; i++) {
        const OrbCell *cell = &cells[i];
        bool fired = brain.fired[brain.large][i >> 3] & (1u << (i & 7));
        const float potential = cell->v / (1 + cell->a);
        view.active[i] = fired || cell->refractory;
        view.potential += orb_clip(fabsf(potential)) / view.n;
        view.charge[i] = (uint8_t)(255 * orb_clip(potential));
        if (fired) {
            spikes++;
            x += orb_pos[3 * i];
            z += orb_pos[3 * i + 2];
        }
    }
    orb_flow(&flow, x, z, spikes, view.n);
    return spikes;
}

static void restore(nvs_handle_t nvs)
{
    OrbMemory memory;
    size_t size = sizeof(memory);
    if (nvs_get_blob(nvs, ORB_KEY, &memory, &size) == ESP_OK && size == sizeof(memory)) {
        ESP_LOGI(TAG, "brain restored=%d", orb_restore(&brain, &memory));
    }
    WorldMemory learned;
    size = sizeof(learned);
    if (nvs_get_blob(nvs, "world1", &learned, &size) == ESP_OK &&
        size == sizeof(learned) && world_valid(&learned)) {
        world.memory = learned;
        ESP_LOGI(TAG, "world restored");
    }
}

static void save(nvs_handle_t nvs)
{
    OrbMemory memory;
    if (!orb_pack(&memory, &brain)) return;
    world.memory.version = WORLD_SCHEMA;
    world.memory.checksum = world_checksum(&world.memory);
    if (nvs_set_blob(nvs, ORB_KEY, &memory, sizeof(memory)) != ESP_OK ||
        nvs_set_blob(nvs, "world1", &world.memory, sizeof(world.memory)) != ESP_OK ||
        nvs_commit(nvs) != ESP_OK) {
        ESP_LOGW(TAG, "checkpoint failed");
    }
}

void app_main(void)
{
    nvs_handle_t nvs;
    bool persistent = nvs_flash_init() == ESP_OK &&
                      nvs_open("orbe_p4", NVS_READWRITE, &nvs) == ESP_OK;
    if (persistent) restore(nvs);
    esp_lcd_panel_handle_t panel = tft_init();
    void *fb0, *fb1;
    ESP_ERROR_CHECK(esp_lcd_dpi_panel_get_frame_buffer(panel, 2, &fb0, &fb1));
    uint16_t *buffers[] = {fb0, fb1};
    unsigned back = 1;
    static uint16_t line[IMAGE];
    const int x = (TFT_WIDTH - IMAGE) / 2, y = (TFT_HEIGHT - IMAGE) / 2;
    orbe_audio_start();
    const unsigned ram_caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    const unsigned psram_caps = MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT;
    float angle = 0;
    uint32_t previous_us = 0;
    uint64_t checkpoint_at = (uint64_t)esp_timer_get_time() + 60000000;
    unsigned spikes = 0;
    unsigned tick = 0, frames = 0;
    int64_t last = esp_timer_get_time(), next_step = last, report = last;
    WorldSample sample = {0};
    WorldPrediction prediction = {0};
    for (;;) {
        const TickType_t deadline = xTaskGetTickCount();
        int64_t start = esp_timer_get_time();
        const uint32_t audio = orbe_audio_state();
        const unsigned mode = audio >> 8;
        const float envelope = (audio & 255) / 255.f;
        const bool update = start >= next_step;
        if (update) {
            next_step += 100000;
            if (next_step <= start) next_step = start + 100000;
            sample = (WorldSample) {
                .ms = (uint32_t)(start / 1000), .phase = tick == 0 ? WM_BOOT : mode == AUDIO_MIC ? WM_LISTEN : mode == AUDIO_PLAY ? WM_SPEAK : mode == AUDIO_WAIT ? WM_THINK : mode == AUDIO_ERROR ? WM_ERROR : WM_IDLE,
                .value = {
                    heap_caps_get_free_size(ram_caps), heap_caps_get_largest_free_block(MALLOC_CAP_DMA),
                    heap_caps_get_free_size(psram_caps), heap_caps_get_largest_free_block(psram_caps),
                    previous_us,
                },
            };
            prediction = world_step(&world, &sample);
            const float input[4] = {
                orb_clip(previous_us / 100000.f),
                1.f - orb_clip(sample.value[WM_RAM] / (float)heap_caps_get_total_size(ram_caps)),
                1.f - orb_clip(sample.value[WM_PSRAM] / (float)heap_caps_get_total_size(psram_caps)),
                mode ? envelope : orb_clip(prediction.expected[WM_COMPUTE] / 100000.f),
            };
            orb_step(&brain, input);
            spikes += snapshot();
            tick++;
        }
        // Integrate neural angular velocity at the measured frame interval.
        float dt = fminf(1.f, (start - last) / 100000.f);
        last = start;
        angle = remainderf(angle + .7f * flow.turn * dt, 6.2831853f);
        memset(grid, 0, sizeof(grid));
        scene(angle);
        if (mode) {
            uint16_t color = mode == AUDIO_MIC ? 0x07ff : mode == AUDIO_WAIT ? 0x981f : mode == AUDIO_ERROR ? 0xf800 : 0xfda0;
            int width = 3 + (int)(70 * envelope);
            for (int dx=-width;dx<=width;dx++) {
                light_at(96+dx,179,color,255);
                light_at(96+dx,180,color,255);
            }
        }
        if (flow.burst > .08f) {
            int radius = 19 + (int)(26 * (1 - flow.burst));
            for (int d = 0; d < 192; d++) {
                float phase = d * (6.2831853f / 192);
                shine(96 + radius * cosf(phase), 94 + radius * sinf(phase), 2,
                      rgb565(orb_rgb[5], 1), (unsigned)(200 * flow.burst));
            }
        }
        // Expand each unique row once in SRAM and write to the inactive DPI buffer.
        uint16_t *image = buffers[back];
        for (int sy = 0; sy < GRID; sy++) {
            const uint16_t *row = &grid[sy * GRID];
            for (int j = 0; j < IMAGE; j++) line[j] = row[j * GRID / IMAGE];
            int begin = (sy * IMAGE + GRID - 1) / GRID;
            int end = ((sy + 1) * IMAGE + GRID - 1) / GRID;
            for (int j = begin; j < end; j++)
                memcpy(image + (y + j) * TFT_WIDTH + x, line, sizeof(line));
        }
        ESP_ERROR_CHECK(esp_lcd_panel_draw_bitmap(panel, x, y, x + IMAGE, y + IMAGE, image));
        back ^= 1;
        previous_us = esp_timer_get_time() - start;
        frames++;
        if (mode != AUDIO_WAIT && update && (tick % 50 == 0 || brain.pulse == 8)) {
            unsigned fps10 = (unsigned)((uint64_t)frames * 10000000 / (start - report + 1));
            ESP_LOGI(TAG, "n=%u spikes=%u growth=%u render_us=%" PRIu32
                          " ram=%" PRIu32 " psram=%" PRIu32 " world_scored=%u fps10=%u",
                     view.n, spikes, brain.pulse == 8, previous_us,
                     sample.value[WM_RAM], sample.value[WM_PSRAM], world.scored, fps10);
            report = start;
            frames = spikes = 0;
        }
        if (update && persistent && (uint64_t)start >= checkpoint_at && !world_defer(sample.phase, &prediction)) {
            save(nvs);
            checkpoint_at = (uint64_t)start + 900000000;
        }
        TickType_t next = deadline;
        if (!xTaskDelayUntil(&next, pdMS_TO_TICKS(33))) vTaskDelay(1);
    }
}
