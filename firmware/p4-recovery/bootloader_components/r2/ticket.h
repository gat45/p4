// SPDX-License-Identifier: GPL-3.0
#pragma once
#include <stdint.h>
#include <stddef.h>

#define R2_SECTOR 0x13000u
#define R2_ARMED 0x52324231u
typedef struct {
    uint32_t size;
    uint8_t digest[32];
    uint32_t crc;
    uint32_t commit;
} r2_ticket_t;
