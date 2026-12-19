// R2.14 P4 host only. Included before the CCCR helpers in the generated guest.
#pragma once
#include <cstdio>
#include <cstdint>

namespace r214 {
// The C6 SDIO peripheral can enumerate before its driver sets IOR1.
// Re-sample while the interface is cold, *before* writing IOE. Some
// devices wait for IOE by design, so this is not a permanent precondition.
template<class Read, class Wait>
bool settle(Read read, Wait wait, uint8_t &ioe, uint8_t &ior) {
    if ((ioe | ior) & 2) return true;
    unsigned ms=0;
    for (; ms<500 && !(ior&2);) {
        wait(25);
        ms+=25;
        if (!read(3,ior)) {
            printf("R2.14 SDIO pre-enable IOR lost after wait_ms=%u\n",ms);
            return false;
        }
    }
    // Never use stale IOE bits across the observation window.
    if (!read(2,ioe)) return false;
    printf("R2.14 SDIO before IOE wait_ms=%u IOE=%02x IOR=%02x\n",ms,ioe,ior);
    return true;
}

// Keep the clock and width constant for one fresh enumeration after a
// control-plane failure. Do not retry a payload transfer at the same rate.
// The last pass is the previously validated slow profile.
template<class Start, class Ready, class Verify, class Wait>
bool probe(Start start, Ready ready, Verify verify, Wait wait) {
    for (unsigned attempt=0;attempt<3;++attempt) {
        const bool slow=attempt==2;
        if (attempt==1) wait(100);
        printf("R2.14 SDIO attempt=%u target_khz=%u width=%u\n",
               attempt+1,slow?400u:20000u,slow?1u:4u);
        if (!start(slow)) {
            puts("R2.14 SDIO enumeration unavailable");
            continue;
        }
        if (!ready()) {
            puts("R2.14 SDIO control phase failed");
            continue;
        }
        if (verify()) {
            printf("R2.14 SDIO AT verified attempt=%u\n",attempt+1);
            return true;
        }
        puts("R2.14 SDIO data phase failed");
        if (!slow) attempt=1; // jump to slow profile after CMD53/AT failure
    }
    return false;
}
} // namespace r214
