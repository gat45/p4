"""Generate a separate Meck-P4 v0.9.2 TFT main.cpp. No edits to the checkout."""
from pathlib import Path
import sys
import shutil

source,destination=map(Path,sys.argv[1:3])
src=source/'main/examples/lvgl_9_ui/main.cpp'
s=src.read_text(encoding='utf8')
edits=[
    ('#include "sdkconfig.h"', '#include "sdkconfig.h"\n#include "p4_watch.h"'),
    ('void lvgl_ui_task(void *arg)\n{', '''void lvgl_ui_task(void *arg)
{
    esp_task_wdt_user_handle_t monitor = nullptr;
    ESP_ERROR_CHECK(p4_watch_start(15000, &monitor));'''),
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
destination.mkdir(exist_ok=False)
shutil.copyfile(Path(__file__).with_name('p4_watch.h'),destination/'p4_watch.h')
(destination/'main.cpp').write_text(s,encoding='utf8')
