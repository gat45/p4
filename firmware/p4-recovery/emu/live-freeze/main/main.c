#include <stdio.h>
#include "esp_task_wdt.h"

void app_main(void) {
    puts("LIVE FREEZE guest entered");
    fflush(stdout);
    /* Subscribe this task explicitly: the idle-task-only configuration would
       not detect a blocked app_main loop on every emulator revision. */
    esp_task_wdt_add(NULL);
    puts("LIVE FREEZE watchdog subscribed");
    fflush(stdout);
    for (;;) {
        /* Deliberately do not yield or reset the task watchdog. */
    }
}
