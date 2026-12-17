// SPDX-License-Identifier: GPL-3.0
#include <string.h>
#include "sdkconfig.h"
#include "esp_rom_sys.h"
#include "esp_rom_crc.h"
#include "bootloader_utility.h"
#include "bootloader_flash_priv.h"
#include "esp_image_format.h"
#include "ticket.h"

#if !CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE || CONFIG_BOOTLOADER_SKIP_VALIDATE_IN_DEEP_SLEEP || CONFIG_BOOTLOADER_SKIP_VALIDATE_ALWAYS || CONFIG_BOOTLOADER_SKIP_VALIDATE_ON_POWER_ON || CONFIG_BOOTLOADER_FACTORY_RESET || CONFIG_BOOTLOADER_APP_TEST || CONFIG_SECURE_FLASH_ENC_ENABLED || CONFIG_SECURE_BOOT
#error "Unsupported R2 boot configuration"
#endif
_Static_assert(sizeof(r2_ticket_t)==44, "R2 ticket ABI");

static bool consume(const bootloader_state_t *bs, int selected) {
#ifdef P4_LIVE_TABLE
    esp_partition_info_t row;
    esp_rom_printf("R2 live select=%d count=%u f=%x/%x a0=%x/%x a1=%x/%x\n",
        selected,(unsigned)bs->app_count,(unsigned)bs->factory.offset,
        (unsigned)bs->factory.size,(unsigned)bs->ota[0].offset,
        (unsigned)bs->ota[0].size,(unsigned)bs->ota[1].offset,
        (unsigned)bs->ota[1].size);
    if (bs->factory.offset!=0x20000 || bs->factory.size!=0xe0000 ||
        bs->app_count!=2 || bs->ota[0].offset!=0x100000 ||
        bs->ota[0].size!=0x680000 || bs->ota[1].offset!=0x780000 ||
        bs->ota[1].size!=0x7e0000 || bs->ota_info.offset!=0xf000 ||
        bs->ota_info.size!=8192 || bs->test.size || selected!=1 ||
        bootloader_flash_read(CONFIG_PARTITION_TABLE_OFFSET + 3*sizeof(row), &row,sizeof(row),true) ||
        row.type!=0 || row.subtype!=0 || row.pos.offset!=0x20000 || row.pos.size!=0xe0000 ||
        bootloader_flash_read(CONFIG_PARTITION_TABLE_OFFSET + 5*sizeof(row), &row,sizeof(row),true) ||
        row.type!=0 || row.subtype!=0x11 || row.pos.offset!=0x780000 || row.pos.size!=0x7e0000) return false;
#else
    // Refuse to touch the reserved sector on any other partition layout.
    esp_partition_info_t row;
    if (bs->factory.offset!=0x20000 || bs->factory.size!=0x180000 ||
        bs->app_count!=1 || bs->ota[0].offset!=0x1a0000 ||
        bs->ota[0].size!=0xd80000 || bs->ota_info.offset!=0xf000 ||
        bs->ota_info.size!=8192 || bs->test.size ||
        bootloader_flash_read(CONFIG_PARTITION_TABLE_OFFSET + 4*sizeof(row), &row,sizeof(row),true) ||
        row.type!=1 || row.subtype!=0x41 || row.pos.offset!=R2_SECTOR ||
        row.pos.size!=4096 || row.flags || memcmp(row.label,"launch",7)) return false;
#endif

    r2_ticket_t t;
    if (bootloader_flash_read(R2_SECTOR,&t,sizeof(t),true) || t.commit!=R2_ARMED) return false;
    // Invalidate before any handoff. A torn marker is never a grant.
    const uint32_t addr=R2_SECTOR+offsetof(r2_ticket_t,commit);
    uint32_t zero=0, check=~0u;
    if (bootloader_flash_write(addr,&zero,4,false) ||
        bootloader_flash_read(addr,&check,4,true) || check) return false;
    int reason=esp_rom_get_reset_reason(0);
    if ((reason!=RESET_REASON_CORE_SW && reason!=RESET_REASON_CPU0_SW) ||
        selected!=
#ifdef P4_LIVE_TABLE
        1 ||
#else
        0 ||
#endif
        t.crc!=esp_rom_crc32_le(0,(const uint8_t*)&t,offsetof(r2_ticket_t,crc))) return false;
    esp_image_metadata_t meta;
    return esp_image_verify(ESP_IMAGE_VERIFY,
#ifdef P4_LIVE_TABLE
           &bs->ota[1],
#else
           &bs->ota[0],
#endif
           &meta)==ESP_OK &&
           meta.image.hash_appended && meta.image_len==t.size &&
           !memcmp(t.digest,meta.image_digest,32);
}

extern void __real_bootloader_utility_load_boot_image(const bootloader_state_t *,int) __attribute__((noreturn));
void __attribute__((noreturn)) __wrap_bootloader_utility_load_boot_image(const bootloader_state_t *bs, int index) {
    bool once=consume(bs,index);
    bootloader_state_t safe=*bs;
    safe.test.size=0;
    safe.app_count=once?
#ifdef P4_LIVE_TABLE
        2
#else
        1
#endif
        :0; // No forward scan to OTA if factory is damaged.
#ifdef P4_LIVE_TABLE
    if (once) safe.ota[0].size=0;
    else { safe.ota[0].size=0; safe.ota[1].size=0; }
#else
    if (!once) safe.ota[0].size=0;
#endif
    esp_rom_printf(once ? "R2: ticket consumed, guest once\n" : "R2: factory only\n");
    __real_bootloader_utility_load_boot_image(&safe,once?
#ifdef P4_LIVE_TABLE
        1
#else
        0
#endif
        :FACTORY_INDEX);
}
