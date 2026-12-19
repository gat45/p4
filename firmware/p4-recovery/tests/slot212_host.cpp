// Run the actual slot adapter with mocked ESP-IDF calls.
#include <cassert>
#include <cstdlib>
#include <memory>
#include "../guest/r212.hpp"
using gpio_num_t=int;
using esp_err_t=int;
using esp_pm_lock_handle_t=int*;
constexpr int SDMMC_HOST_SLOT_1=1, ESP_OK=0, ESP_PM_APB_FREQ_MAX=1;
constexpr int SDMMC_FREQ_PROBING=400, SDMMC_FREQ_DEFAULT=20000;
constexpr int SDMMC_HOST_FLAG_ALLOC_ALIGNED_BUF=8, SDMMC_HOST_FLAG_1BIT=1;
constexpr int SDMMC_HOST_FLAG_4BIT=2, SDMMC_HOST_FLAG_8BIT=4;
constexpr int SDMMC_HOST_FLAG_DDR=16, SDMMC_SLOT_FLAG_INTERNAL_PULLUP=1;
struct sdmmc_host_state_t { int num_of_init_slots=0; };
struct sdmmc_slot_config_t {int clk,cmd,d0,d1,d2,d3,width,flags;};
struct sdmmc_host_t {int flags,slot,max_freq_khz;void *dma_aligned_buffer;};
struct sdmmc_card_t {
    sdmmc_host_t host{};
    int is_sdio=1,num_io_functions=1,real_freq_khz=0,log_bus_width=0;
};
#define SDMMC_HOST_DEFAULT() { 7,1,400,nullptr }
#define SDMMC_SLOT_CONFIG_DEFAULT() {}
struct {struct {int val=0;} idsts;} SDMMC;
int slots=0, locks=0, buffers=0, width=0, acquired=0;
bool continuous=false, fail_card=false, fail_lock=false;
int sdmmc_host_get_state(sdmmc_host_state_t *s){s->num_of_init_slots=slots;return 0;}
int sdmmc_host_init(){return 0;}
int sdmmc_host_init_slot(int slot,sdmmc_slot_config_t *s) {
    assert(!slots && slot==1 && s->clk==18 && s->cmd==19);
    width=s->width; ++slots; return 0;
}
int sdmmc_card_init(sdmmc_host_t *h,sdmmc_card_t *c) {
    assert(h->slot==1 && slots==1 && acquired==1);
    assert((width==1) == !(h->flags&SDMMC_HOST_FLAG_4BIT));
    c->host=*h; c->host.dma_aligned_buffer=malloc(512); ++buffers;
    c->log_bus_width=(width==4?2:0); c->real_freq_khz=h->max_freq_khz;
    return fail_card?0x107:0;
}
int sdmmc_host_deinit_slot(int n){assert(n==1 && slots==1);--slots;return 0;}
int sdmmc_host_set_cclk_always_on(int n,bool on){assert(n==1);continuous=on;return 0;}
int esp_pm_lock_create(int,int,const char *,int **h){++locks;*h=&locks;return 0;}
int esp_pm_lock_acquire(int*){if(fail_lock) return -1; ++acquired;return 0;}
int esp_pm_lock_release(int*){--acquired;return 0;}
int esp_pm_lock_delete(int*){--locks;return 0;}
struct Hardware_Sdio {
    int _port=1,_clk=18,_cmd=19,_d0=14,_d1=15,_d2=16,_d3=17,_freq_hz=0,_width=0;
    std::unique_ptr<sdmmc_card_t> _sdio_handle=std::make_unique<sdmmc_card_t>();
    bool begin(int32_t);
};
void counted_free(void *p){--buffers;std::free(p);}
#define free counted_free
#include "../guest/sdio212.inc"
#undef free
int main(){
    Hardware_Sdio hw;
    auto start=[&](unsigned pass){return hw.begin(pass ? SDMMC_FREQ_PROBING : SDMMC_FREQ_DEFAULT);};
    auto narrow=[](){assert(continuous); return width==1;};
    fail_lock=true;
    assert(!r212::link(start,narrow)); p4_finish_probe(false);
    assert(!locks && !slots && !buffers && !acquired);
    fail_lock=false;
    for(int i=0;i<100;++i){
        fail_card=(i%2==0);
        assert(!r212::link(start,[](){return false;})); p4_finish_probe(false);
        assert(!continuous && !buffers && !locks && !slots && !acquired);
    }
    assert(r212::link(start,narrow));p4_finish_probe(true);
    assert(!continuous && buffers==1 && slots==1 && !locks && !acquired);
    ++slots; // SD mounted
    assert(!r212::link(start,narrow)); p4_finish_probe(false);
    assert(slots==2 && buffers==1 && !locks && !acquired);
    release_card();
    puts("PASS 100 failed probes, fallback, PM/clock/DMA cleanup, shared slot guard");
}
