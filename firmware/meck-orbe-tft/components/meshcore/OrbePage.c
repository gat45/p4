#include "sdkconfig.h"
#ifdef CONFIG_SCREEN_TYPE_HI8561
#include "OrbePage.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "orbe/cortex.h"
#include "orbe/orb_flow.h"
#include "orbe/orb_world.h"

extern bool meck_screen_is_off(void);

enum { GRID = 192 };
typedef struct {
    Orb brain;
    OrbFlow flow;
    OrbWorld world;
    float angle;
    uint32_t previous_us;
    int64_t last_us;
    uint16_t grid[GRID * GRID];
} Orbe;

typedef struct {
    lv_obj_t *tileview, *tile, *screen, *canvas, *label;
    lv_timer_t *timer;
} OrbePage;

// All UI and model state is owned by the LVGL task. Allocate on first visit.
static Orbe *engine;
static uint16_t *grid;
static struct {
    float rates[11];
    uint8_t active[200], charge[200];
    unsigned n, pulse;
} view;

static uint16_t rgb565(uint32_t color, float intensity)
{
    unsigned r = ((color >> 16) & 255) * intensity;
    unsigned g = ((color >> 8) & 255) * intensity;
    unsigned b = (color & 255) * intensity;
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3);
}
#define ORB_RAM
#include "orbe/scene.h"

static void render(Orbe *o, int64_t now)
{
    const unsigned ram = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    const unsigned psram = MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT;
    if (o->last_us && now - o->last_us > 500000) {
        orb_gap(&o->brain);
        o->flow = (OrbFlow){0};
    }
    o->last_us = now;
    const WorldSample sample = {
        .ms = (uint32_t)(now / 1000), .phase = WM_IDLE,
        .value = {
            heap_caps_get_free_size(ram), heap_caps_get_largest_free_block(MALLOC_CAP_DMA),
            heap_caps_get_free_size(psram), heap_caps_get_largest_free_block(psram),
            o->previous_us,
        },
    };
    WorldPrediction prediction = world_step(&o->world, &sample);
    const float input[4] = {
        orb_clip(o->previous_us / 200000.f),
        1.f - orb_clip(sample.value[WM_RAM] / (float)heap_caps_get_total_size(ram)),
        1.f - orb_clip(sample.value[WM_PSRAM] / (float)heap_caps_get_total_size(psram)),
        orb_clip(prediction.expected[WM_COMPUTE] / 200000.f),
    };
    orb_step(&o->brain, input);

    const unsigned large = o->brain.large;
    view.n = 100 + 100 * large;
    view.pulse = o->brain.pulse;
    memcpy(view.rates, o->brain.net[large].rates, sizeof(view.rates));
    const OrbCell *cells = o->brain.cells + 100 * large;
    float x = 0, z = 0;
    unsigned spikes = 0;
    for (unsigned i = 0; i < view.n; i++) {
        const bool fired = o->brain.fired[large][i >> 3] & (1u << (i & 7));
        view.active[i] = fired || cells[i].refractory;
        view.charge[i] = (uint8_t)(255 * orb_clip(cells[i].v / (1 + cells[i].a)));
        if (fired) {
            spikes++;
            x += orb_pos[3 * i];
            z += orb_pos[3 * i + 2];
        }
    }
    orb_flow(&o->flow, x, z, spikes, view.n);
    o->angle = remainderf(o->angle + .7f * o->flow.turn, 6.2831853f);
    memset(grid, 0, sizeof(o->grid));
    scene(o->angle);
    if (o->flow.burst > .08f) {
        const int radius = 19 + (int)(26 * (1 - o->flow.burst));
        for (int i = 0; i < 128; i++) {
            const float phase = i * (6.2831853f / 128);
            shine(96 + radius * cosf(phase), 94 + radius * sinf(phase), 2,
                  rgb565(orb_rgb[5], 1), (unsigned)(200 * o->flow.burst));
        }
    }
    o->previous_us = (uint32_t)(esp_timer_get_time() - now);
}

static void refresh(lv_timer_t *timer)
{
    OrbePage *page = lv_timer_get_user_data(timer);
    if (meck_screen_is_off() || lv_screen_active() != page->screen ||
        lv_tileview_get_tile_act(page->tileview) != page->tile) return;
    if (!page->canvas) {
        if (!engine) engine = heap_caps_calloc(1, sizeof(*engine), MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
        if (!engine) {
            lv_label_set_text(page->label, "Orbe: PSRAM unavailable");
            lv_timer_pause(timer);
            return;
        }
        grid = engine->grid;
        page->canvas = lv_canvas_create(page->tile);
        lv_canvas_set_buffer(page->canvas, grid, GRID, GRID, LV_COLOR_FORMAT_RGB565);
        lv_obj_center(page->canvas);
        lv_display_t *display = lv_obj_get_display(page->tile);
        if (lv_display_get_horizontal_resolution(display) >= 384 &&
            lv_display_get_vertical_resolution(display) >= 440) {
            lv_image_set_scale(page->canvas, 512);
        }
        lv_obj_clear_flag(page->canvas, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_SCROLLABLE);
    }
    render(engine, esp_timer_get_time());
    lv_obj_invalidate(page->canvas);
}

static void page_deleted(lv_event_t *event)
{
    OrbePage *page = lv_event_get_user_data(event);
    if (page->timer) lv_timer_delete(page->timer);
    lv_free(page);
}

void meck_orbe_page_create(lv_obj_t *tileview, lv_obj_t *tile)
{
    OrbePage *page = lv_malloc_zeroed(sizeof(*page));
    if (!page) return;
    page->tileview = tileview;
    page->tile = tile;
    page->screen = lv_obj_get_screen(tile);
    page->label = lv_label_create(tile);
    lv_label_set_text(page->label, "Orbe");
    lv_obj_set_style_text_color(page->label, lv_color_white(), 0);
    lv_obj_align(page->label, LV_ALIGN_TOP_MID, 0, 64);
    page->timer = lv_timer_create(refresh, 200, page);
    lv_obj_add_event_cb(tile, page_deleted, LV_EVENT_DELETE, page);
}
#endif
