"""Generate a separate Meck-P4 v0.9.2 TFT main.cpp. No edits to the checkout."""
from pathlib import Path
import sys
import shutil

source,destination=map(Path,sys.argv[1:3])
src=source/'main/examples/lvgl_9_ui/main.cpp'
s=src.read_text(encoding='utf8')
edits=[
    ('.min_freq_mhz = 40,', '''// IDF 5.5 computes its APB_MAX CPU mode from the current APB clock.
            // Early P4 supports 40/90/180/360 MHz, but ESP-EMU reports 100.
#if CONFIG_ESP32P4_SELECTS_REV_LESS_V3
            .min_freq_mhz = p4_min_freq,
#else
            .min_freq_mhz = 40,
#endif'''),
    ('extern "C" void app_main(void)\n{', '''extern "C" void app_main(void)
{
#if CONFIG_ESP32P4_SELECTS_REV_LESS_V3
    const int apb = esp_clk_apb_freq() / 1000000;
    const int p4_min_freq = apb <= 40 || apb == 90 || apb == 180 || apb == 360
                          ? 40 : (apb < 90 ? 90 : (apb < 180 ? 180 : 360));
    printf("Meck clock APB=%d floor=%d MHz\\n", apb, p4_min_freq);
#endif'''),
    ('#include "sdkconfig.h"', '#include "sdkconfig.h"\n#include "p4_watch.h"\n#include "p4_nvs.h"\n#include "esp_private/esp_clk.h"'),
    ('void lvgl_ui_task(void *arg)\n{', '''void lvgl_ui_task(void *arg)
{
    esp_task_wdt_user_handle_t monitor = nullptr;
    ESP_ERROR_CHECK(p4_watch_start(15000, &monitor));\n    puts("Meck WDT armed 15000ms");'''),
    ('time_till_next_ms = lv_timer_handler();\n        _lock_release(&lvgl_api_lock);',
     '''time_till_next_ms = lv_timer_handler();
        _lock_release(&lvgl_api_lock);
        ESP_ERROR_CHECK(p4_watch_progress(monitor));
        // LV_NO_TIMER_READY is unbounded, even if LVGL is healthy.
        if (time_till_next_ms > 1000) time_till_next_ms = 1000;''')]
for before,after in edits:
    if s.count(before)!=1:
        raise ValueError(before)
    s=s.replace(before,after)
if sys.argv[3:]==['--emu-freeze']:
    anchor="ESP_ERROR_CHECK(p4_watch_progress(monitor));"
    assert s.count(anchor)==1
    s=s.replace(anchor,anchor+"""
        static unsigned frames;
        if (++frames==4) {
            puts("EMU ONLY LVGL frozen after four updates");
            fflush(stdout);
            for (;;) vTaskDelay(pdMS_TO_TICKS(100));
        }""")
elif sys.argv[3:]:
    raise ValueError("Unexpected arguments")
destination.mkdir(exist_ok=False)
shutil.copyfile(Path(__file__).with_name('p4_watch.h'),destination/'p4_watch.h')
(destination/'main.cpp').write_text(s,encoding='utf8')

shutil.copyfile(Path(__file__).with_name('p4_nvs.h'),destination/'p4_nvs.h')
(destination/'meck-nvs.cmake').write_text(
    'target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=nvs_flash_init,--wrap=nvs_open,--wrap=nvs_flash_erase,--wrap=nvs_flash_deinit")\n',
    encoding='utf8')
