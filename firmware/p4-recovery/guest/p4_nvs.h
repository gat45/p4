// SPDX-License-Identifier: GPL-3.0
// Included once by Meck main.cpp. Link with the flags in meck.py.
#pragma once
#include "esp_partition.h"
#include "nvs_flash.h"
#include "nvs.h"

static constexpr char kMeckStore[] = "mesh_nvs";
extern "C" esp_err_t __wrap_nvs_flash_init(void) {
    auto part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA,
                                         ESP_PARTITION_SUBTYPE_DATA_NVS, kMeckStore);
    if (!part || part->address != 0xf60000 || part->size != 0x10000) {
        puts("Meck NVS layout refused");
        return ESP_ERR_NOT_FOUND;
    }
    const auto err = nvs_flash_init_partition(kMeckStore);
    printf("Meck NVS mesh_nvs init=%d\n", (int)err);
    return err;
}
extern "C" esp_err_t __wrap_nvs_open(const char *ns, nvs_open_mode_t mode, nvs_handle_t *out) {
    return nvs_open_from_partition(kMeckStore, ns, mode, out);
}
// A global auto-repair must never wipe the shared default NVS.
extern "C" esp_err_t __wrap_nvs_flash_erase(void) { return ESP_ERR_NOT_SUPPORTED; }
extern "C" esp_err_t __wrap_nvs_flash_deinit(void) {
    return nvs_flash_deinit_partition(kMeckStore);
}
