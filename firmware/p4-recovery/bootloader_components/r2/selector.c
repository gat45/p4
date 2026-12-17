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
    // Refuse to touch the reserved sector on any other partition layout.
    esp_partition_info_t row;
    if (bs->factory.offset!=0x20000 || bs->factory.size!=0x180000 ||
        bs->app_count!=1 || bs->ota[0].offset!=0x1a0000 ||
        bs->ota[0].size!=0xd80000 || bs->ota_info.offset!=0xf000 ||
        bs->ota_info.size!=8192 || bs->test.size ||
        bootloader_flash_read(CONFIG_PARTITION_TABLE_OFFSET + 4*sizeof(row), &row,sizeof(row),true) ||
        row.type!=1 || row.subtype!=0x41 || row.pos.offset!=R2_SECTOR ||
        row.pos.size!=4096 || row.flags || memcmp(row.label,"launch",7)) return false;

    r2_ticket_t t;
    if (bootloader_flash_read(R2_SECTOR,&t,sizeof(t),true) || t.commit!=R2_ARMED) return false;
    // Invalidate before any handoff. A torn marker is never a grant.
    const uint32_t addr=R2_SECTOR+offsetof(r2_ticket_t,commit);
    uint32_t zero=0, check=~0u;
    if (bootloader_flash_write(addr,&zero,4,false) ||
        bootloader_flash_read(addr,&check,4,true) || check) return false;
    int reason=esp_rom_get_reset_reason(0);
    if ((reason!=RESET_REASON_CORE_SW && reason!=RESET_REASON_CPU0_SW) ||
        selected!=0 || t.crc!=esp_rom_crc32_le(0,(const uint8_t*)&t,offsetof(r2_ticket_t,crc))) return false;
    esp_image_metadata_t meta;
    return esp_image_verify(ESP_IMAGE_VERIFY,&bs->ota[0],&meta)==ESP_OK &&
           meta.image.hash_appended && meta.image_len==t.size &&
           !memcmp(t.digest,meta.image_digest,32);
}

extern void __real_bootloader_utility_load_boot_image(const bootloader_state_t *,int) __attribute__((noreturn));
void __attribute__((noreturn)) __wrap_bootloader_utility_load_boot_image(const bootloader_state_t *bs, int index) {
    bool once=consume(bs,index);
    bootloader_state_t safe=*bs;
    safe.test.size=0;
    safe.app_count=once?1:0; // No forward scan to OTA if factory is damaged.
    if (!once) safe.ota[0].size=0;
    esp_rom_printf(once ? "R2: ticket consumed, guest once\n" : "R2: factory only\n");
    __real_bootloader_utility_load_boot_image(&safe,once?0:FACTORY_INDEX);
}
