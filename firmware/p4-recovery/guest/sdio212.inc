// Inserted inside Cpp_Bus_Driver in hardware_sdio.cpp. One P4 slot 1 owner.
// sdmmc_card_init clears the descriptor, so release its aligned buffer FIRST.
namespace {
constexpr int kAtSlot=SDMMC_HOST_SLOT_1;
sdmmc_card_t *at_card=nullptr;
esp_pm_lock_handle_t at_lock=nullptr;

void release_card() {
    if (!at_card) return;
    if (at_card->host.dma_aligned_buffer) {
        free(at_card->host.dma_aligned_buffer);
        at_card->host.dma_aligned_buffer=nullptr;
    }
    at_card=nullptr;
}
}
void p4_finish_probe(bool ok) {
    if (!at_lock) return;
    if (at_card) {
        printf("R2.12 SDIO done=%d IDSTS=0x%08lx\n",ok,(unsigned long)SDMMC.idsts.val);
        sdmmc_host_set_cclk_always_on(kAtSlot,false);
        if (!ok) {
            sdmmc_host_deinit_slot(kAtSlot);
            release_card();
        }
    }
    esp_pm_lock_release(at_lock);
    esp_pm_lock_delete(at_lock);
    at_lock=nullptr;
}

bool Hardware_Sdio::begin(int32_t freq_hz)
{
    if (!_sdio_handle || static_cast<int>(_port)!=kAtSlot) return false;
    const bool narrow=freq_hz==SDMMC_FREQ_PROBING;
    // This driver is the only SDIO client before the SD card mounts.
    // Avoid the upstream global sdmmc_host_deinit() on retry.
    if (at_lock) p4_finish_probe(false);
    sdmmc_host_state_t state{};
    if (sdmmc_host_get_state(&state)!=ESP_OK) return false;
    if (state.num_of_init_slots) {
        puts("R2.12 SDIO re-enumeration deferred: shared controller busy");
        return false;
    }
    if (esp_pm_lock_create(ESP_PM_APB_FREQ_MAX,0,"at_probe",&at_lock)!=ESP_OK) return false;
    if (esp_pm_lock_acquire(at_lock)!=ESP_OK) {
        esp_pm_lock_delete(at_lock);
        at_lock=nullptr;
        return false;
    }
    if (sdmmc_host_init()!=ESP_OK) return false;
    sdmmc_slot_config_t slot=SDMMC_SLOT_CONFIG_DEFAULT();
    slot.clk=static_cast<gpio_num_t>(_clk);
    slot.cmd=static_cast<gpio_num_t>(_cmd);
    slot.d0=static_cast<gpio_num_t>(_d0);
    slot.d1=static_cast<gpio_num_t>(_d1);
    slot.d2=static_cast<gpio_num_t>(_d2);
    slot.d3=static_cast<gpio_num_t>(_d3);
    slot.width=narrow ? 1 : 4;
    slot.flags|=SDMMC_SLOT_FLAG_INTERNAL_PULLUP;
    const esp_err_t init=sdmmc_host_init_slot(kAtSlot,&slot);
    if (init!=ESP_OK) {
        printf("R2.12 SDIO slot error=%x\n",init);
        return false;
    }
    at_card=_sdio_handle.get();
    sdmmc_host_t host=SDMMC_HOST_DEFAULT();
    host.flags|=SDMMC_HOST_FLAG_ALLOC_ALIGNED_BUF;
    host.slot=kAtSlot;
    host.max_freq_khz=freq_hz;
    if (narrow) {
        host.flags &= ~(SDMMC_HOST_FLAG_4BIT | SDMMC_HOST_FLAG_8BIT | SDMMC_HOST_FLAG_DDR);
        host.flags |= SDMMC_HOST_FLAG_1BIT;
    }
    printf("R2.12 SDIO enumerate width=%u IDSTS=0x%08lx\n",
           (unsigned)slot.width,(unsigned long)SDMMC.idsts.val);
    const esp_err_t err=sdmmc_card_init(&host,at_card);
    if (err!=ESP_OK || !at_card->is_sdio || !at_card->num_io_functions) {
        printf("R2.12 SDIO enumeration failed err=%x funcs=%u\n",err,(unsigned)at_card->num_io_functions);
        return false;
    }
    // IDF gates the clock when it selects the final card frequency.
    // Keep clocks running between CMD52/53 transactions through AT verification.
    if (sdmmc_host_set_cclk_always_on(kAtSlot,true)!=ESP_OK) return false;
    _freq_hz=freq_hz;
    _width=1u<<at_card->log_bus_width;
    printf("R2.12 SDIO requested_khz=%d actual_khz=%d width=%u funcs=%u\n",
           (int)freq_hz,(int)at_card->real_freq_khz,(unsigned)_width,
           (unsigned)at_card->num_io_functions);
    return true;
}
