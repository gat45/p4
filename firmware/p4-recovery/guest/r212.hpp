// R2.12 - shared by the TFT guest and the host fault-injection tests.
#pragma once
#include <cstdint>
#include <cstdio>

namespace r212 {
// Read IOR on both sides of IOE. Avoid a rewrite when F1 was already enabled.
// Espressif ESSL uses CMD52 for these accesses. Never write the ready register.
template<class Bus, class Wait>
bool function1(Bus &bus, Wait wait) {
    auto read = [&](unsigned reg, uint8_t &value) {
        if (bus.read(0,reg,&value)) return true;
        printf("R2.12 SDIO CMD52 read failed reg=0x%x\n",reg);
        return false;
    };
    auto write = [&](unsigned reg,uint8_t value) {
        if (bus.write(0,reg,value)) return true;
        printf("R2.12 SDIO CMD52 write failed reg=0x%x\n",reg);
        return false;
    };
    uint8_t ioe=0, ior=0, irq=0;
    if (!read(2,ioe) || !read(3,ior)) return false;
    printf("R2.12 SDIO pre IOE=%02x IOR=%02x\n",ioe,ior);
    if (!(ioe & 2)) {
        uint8_t echo=0;
        if (!bus.write(0,2,static_cast<uint8_t>(ioe|2),&echo)) {
            puts("R2.12 SDIO CMD52 enable failed");
            return false;
        }
        printf("R2.12 SDIO IOE echo=%02x\n",echo);
    }
    for (unsigned poll=0; poll<60; ++poll) {
        if (poll) wait(10);
        if (!read(3,ior)) return false;
        if (!(ior & 2)) continue;
        if (!read(4,irq) || !write(4,irq|3)) return false;
        for (unsigned base=0x10; base<=0x110; base+=0x100) {
            uint8_t lo=0, hi=0;
            if (!write(base,0) || !write(base+1,2) ||
                !read(base,lo) || !read(base+1,hi)) return false;
            if (lo!=0 || hi!=2) {
                printf("R2.12 SDIO block readback failed base=0x%x\n",base);
                return false;
            }
        }
        printf("R2.12 SDIO F1 ready=1 poll=%u\n",poll+1);
        return true;
    }
    puts("R2.12 SDIO IOR not ready");
    return false;
}

// Probe the normal bus once and re-enumerate once in single-data-line mode.
// No second EN pulse, network join or configuration command on retry.
template<class Start, class Ready>
bool link(Start start, Ready ready) {
    for (unsigned pass=0; pass<2; ++pass) {
        if (start(pass) && ready()) return true;
    }
    return false;
}

// Board-specific readout. A read failure must never trigger calibration.
template<class Gauge, class Wait>
bool gauge(Gauge &g, Wait wait) {
    for (unsigned n=0; n<6; ++n) {
        if (n) wait(100);
        typename Gauge::Operation_Status status{};
        if (!g.get_operation_status(status)) continue;
        if (!status.flag.init_comp || status.flag.cfg_update) {
            printf("R2.12 BQ busy init=%d cfg=%d\n",status.flag.init_comp,status.flag.cfg_update);
            continue;
        }
        const unsigned dc=g.get_design_capacity(), fcc=g.get_full_charge_capacity();
        const unsigned mv=g.get_voltage(), soc=g.get_status_of_charge();
        if (!mv || mv==UINT16_MAX || soc>100 || dc==UINT16_MAX || fcc==UINT16_MAX) continue;
        printf("R2.12 BQ read-only SEC=%u DC=%u FCC=%u mV=%u SOC=%u\n",
               (unsigned)status.sec,dc,fcc,mv,soc);
        if (dc!=1000 || !fcc) puts("R2.12 BQ check capacity; no automatic calibration");
        return true;
    }
    puts("R2.12 BQ invalid or busy; no write");
    return false;
}
} // namespace r212
