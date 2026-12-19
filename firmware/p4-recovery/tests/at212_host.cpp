// g++ -std=c++17 tests/at212_host.cpp -o test && ./test
#include <cassert>
#include "../guest/r212.hpp"
struct Bus {
    uint8_t reg[512]{};
    int polls=0, writes=0, enable=0, fail_after=-1, ready_after=0;
    bool broken=false, corrupt=false;
    bool read(unsigned fn,unsigned a,uint8_t *v) {
        assert(fn==0 && a<512);
        if (broken) return false;
        if (a==3 && (reg[2]&2)) {
            if (++polls==fail_after) {broken=true;return false;}
            *v=polls>ready_after ? 2 : 0;
        } else *v=(a==0x111 && corrupt) ? 0 : reg[a];
        return true;
    }
    bool write(unsigned fn,unsigned a,uint8_t value,uint8_t *echo=nullptr) {
        assert(fn==0 && a!=3 && a<512);
        ++writes;
        if (a==2) ++enable;
        reg[a]=value;
        if(echo) *echo=value;
        return true;
    }
};
struct Gauge {
    struct Operation_Status {
        unsigned sec=3;
        struct {bool init_comp=true,cfg_update=false;} flag;
    };
    unsigned calls=0, errors=0, mv=3860, soc=81;
    bool busy=false;
    bool get_operation_status(Operation_Status &s) {
        s.flag.cfg_update=busy;
        return ++calls>errors;
    }
    unsigned get_design_capacity(){return 1000;}
    unsigned get_full_charge_capacity(){return 1000;}
    unsigned get_voltage(){return mv;}
    unsigned get_status_of_charge(){return soc;}
    // No programming or reset method is available to the boot code.
};
int main(){
    unsigned elapsed=0;
    auto wait=[&](unsigned ms){elapsed+=ms;};
    Bus b;
    auto ready=[&]{return r212::function1(b,wait);};
    b.reg[2]=4;b.reg[4]=8;b.ready_after=3;
    assert(ready() && b.polls==4 && elapsed==30 && b.reg[2]==6 && b.reg[4]==11);
    assert(b.reg[0x11]==2 && b.reg[0x111]==2 && b.enable==1);
    assert(ready() && b.enable==1);
    b=Bus{};b.corrupt=true;assert(!ready());
    b=Bus{};b.ready_after=100;assert(!ready() && b.polls==60 && !b.reg[4]);
    // R2.11: IOE succeeds, then IOR and every later read time out.
    // The test explicitly models both successful and unsuccessful re-enumeration.
    int tries=0;
    assert(r212::link([&](unsigned pass){
        if(pass) assert(b.broken && b.enable==1);
        b=Bus{}; if(!pass) b.fail_after=1; ++tries;return true;
    },ready) && tries==2);
    tries=0;
    assert(!r212::link([&](unsigned){++tries;b=Bus{};b.fail_after=1;return true;},ready));
    assert(tries==2 && !b.reg[4]);
    assert(!r212::link([](unsigned){return false;},[]{assert(false);return true;}));
    Gauge g;
    assert(r212::gauge(g,wait) && g.calls==1);
    g=Gauge{};g.errors=2;assert(r212::gauge(g,wait) && g.calls==3);
    g=Gauge{};g.busy=true;assert(!r212::gauge(g,wait) && g.calls==6);
    g=Gauge{};g.soc=101;assert(!r212::gauge(g,wait));
    g=Gauge{};g.mv=65535;assert(!r212::gauge(g,wait));
    puts("PASS F1/IOR, bounded fallback, verified blocks, read-only BQ, invalid samples");
}
