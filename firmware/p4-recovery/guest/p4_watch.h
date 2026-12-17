// SPDX-License-Identifier: GPL-3.0
#pragma once
#include "esp_task_wdt.h"
#include "sdkconfig.h"
#if !CONFIG_ESP_TASK_WDT_INIT || !CONFIG_ESP_INT_WDT || !CONFIG_ESP_SYSTEM_PANIC_PRINT_REBOOT
#error "Enable task and interrupt watchdogs and panic reboot for P4 guests"
#endif

// Call once from the scheduled guest task. Keep the existing idle mask.
// The timeout and panic policy apply to all TWDT subscribers.
static inline esp_err_t p4_watch_start(uint32_t timeout_ms, esp_task_wdt_user_handle_t *user) {
    if (!user || *user || timeout_ms < 1000) return ESP_ERR_INVALID_ARG;
    esp_task_wdt_config_t cfg = {0};
    cfg.timeout_ms = timeout_ms;
#ifdef CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU0
    cfg.idle_core_mask |= 1;
#endif
#ifdef CONFIG_ESP_TASK_WDT_CHECK_IDLE_TASK_CPU1
    cfg.idle_core_mask |= 2;
#endif
    cfg.trigger_panic = true;
    esp_err_t err = esp_task_wdt_reconfigure(&cfg);
    if (err != ESP_OK) return err;
    return esp_task_wdt_add_user("p4-guest-progress", user);
}

// Only after actual work. Feeding from a timer would hide a stalled application.
static inline esp_err_t p4_watch_progress(esp_task_wdt_user_handle_t user) {
    return esp_task_wdt_reset_user(user);
}
