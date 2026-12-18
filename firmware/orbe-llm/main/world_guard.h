#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <esp_heap_caps.h>
/* Reserve the KV state once at init. The following are conservative headroom
 * thresholds (not a reservation nor an audio/latency guarantee).
 */
static inline bool world_guard_ok(void) {
    const unsigned internal=MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT;
    const unsigned psram=MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT;
    return heap_caps_get_free_size(internal)>32768u &&
           heap_caps_get_largest_free_block(internal)>8192u &&
           heap_caps_get_largest_free_block(MALLOC_CAP_DMA|MALLOC_CAP_INTERNAL)>8192u &&
           heap_caps_get_free_size(psram)>131072u;
}
