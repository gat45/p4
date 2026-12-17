// Test-only application. Never install on a board.
#include <stdio.h>
#include <stdlib.h>
#include "esp_ota_ops.h"
#include "esp_system.h"
#include "esp_err.h"

void app_main(void) {
    const esp_partition_t *running = esp_ota_get_running_partition();
    esp_ota_img_states_t state;
    if (!running || running->subtype != ESP_PARTITION_SUBTYPE_APP_OTA_0) {
        puts("R2 TEST invalid partition");
        return;
    }
    ESP_ERROR_CHECK(esp_ota_get_state_partition(running, &state));
    if (state != ESP_OTA_IMG_PENDING_VERIFY) {
        puts("R2 TEST unexpected relaunch");
        return;
    }
    puts("R2 TEST pending");
    ESP_ERROR_CHECK(esp_ota_mark_app_valid_cancel_rollback());
    ESP_ERROR_CHECK(esp_ota_get_state_partition(running, &state));
    if (state != ESP_OTA_IMG_VALID) {
        puts("R2 TEST confirmation failed");
        return;
    }
    puts("R2 TEST confirmed VALID");
    puts("R2 TEST deliberate abort");
    fflush(stdout);
    abort();
}
