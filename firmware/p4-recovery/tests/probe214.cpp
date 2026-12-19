// Actual generated R2.14 Esp_At::begin, CCCR state machine and slot adapter.
// Tests replace only the IDF API, timing, wire and AT peer.
#include "slot_mock.inc"
#include <vector>
constexpr int DEFAULT_CPP_BUS_DRIVER_VALUE=-1;
enum class Pin_Mode { OUTPUT };
enum class Pin_Status { PULLUP };
struct Peer {
    uint8_t reg[512]{};
    unsigned ms=0, readyAt=0, enabledAt=0, writes=0, attempt=0;
    int failAfter=0;
    bool lost=false;
    bool read(unsigned fn,unsigned a,uint8_t* v) {
        assert(fn==0 && a<512 && *v==0);
        if(lost) return false;
        if(a==3 && (reg[2]&2) && int(attempt)<=failAfter) {
            lost=true;
            return false;
        }
        *v=a==3 ? (ms>=readyAt || (reg[2]&2) ? 2 : 0) : reg[a];
        return true;
    }
    bool write(unsigned fn,unsigned a,uint8_t value,uint8_t *echo=nullptr) {
        assert(!lost && fn==0 && a<512 && a!=3);
        if (a==2) { assert(value==6); enabledAt=ms; ++writes; }
        reg[a]=value;
        if (echo) *echo=value;
        return true;
    }
};
struct Sdio_Guide {
    Hardware_Sdio hw;
    Peer wire;
    std::vector<int> rates;
    bool begin(int32_t freq){
        rates.push_back(freq);
        wire.attempt++;
        wire.lost=false;
        wire.reg[2]=4;
        return hw.begin(freq);
    }
};
int pulses=0;
void pulse(int){++pulses;}
struct Esp_At: Sdio_Guide {
    int _rst=-1, atCalls=0, atFails=0;
    bool banner=false, brokenData=false;
    void (*_rst_callback)(int)=pulse;
    void pin_mode(int,Pin_Mode,Pin_Status){}
    void pin_write(int,int){}
    void delay_ms(int t){wire.ms+=t;}
    struct {bool status;int error_count, receive_total_length_index;} _connect{};
    bool begin(int32_t);
    bool init_esp_at(){
        return r212::function1(wire,[&](unsigned ms){delay_ms(ms);});
    }
    bool init_connect(){if(brokenData && rates.size()==1)_connect.status=false;return banner;}
    bool get_device_id(){return ++atCalls>atFails;}
};
#include "begin.inc"
int main(){
    using V=std::vector<int>;
    for(int test=0;test<10;++test) {
        Esp_At dev;
        pulses=0;
        auto& w=dev.wire;
        if(test==1) w.readyAt=1215; // IOR rises during preflight
        if(test==2) w.readyAt=9999; // device requires IOE first
        if(test==3) { w.readyAt=9999; w.failAfter=1; }
        if(test==4) w.failAfter=2;
        if(test==5) w.failAfter=3;
        if(test==6) dev.atFails=1;
        if(test==7) dev.brokenData=true;
        if(test==8) {dev.banner=true;dev.atFails=2;}
        if(test==9) wrongClock=true;
        bool ok=dev.begin(20000);
        assert(ok==(test!=5 && test!=8 && test!=9));
        assert(ok==dev._connect.status && pulses==3);
        assert(!continuous && !locks && !acquired && buffers==int(ok) && slots==int(ok));
        if(test<3)assert(dev.rates==V{20000});
        if(test==0)assert(w.enabledAt==1100);
        if(test==1)assert(w.enabledAt==1225);
        if(test==2)assert(w.enabledAt==1600);
        if(test==3)assert(dev.rates==V({20000,20000}) && width==4 && w.writes==2);
        if(test==4 || test==5 || test==9)assert(dev.rates==V({20000,20000,400}));
        if(test==4)assert(width==1 && w.writes==3);
        if(test>=6 && test<=8)assert(dev.rates==V({20000,400}));
        if(test==9)assert(!dev.atCalls && !w.writes);
        if(ok){sdmmc_host_deinit_slot(1);release_card();}
        assert(!slots && !buffers);
    }
    puts("PASS 10 R2.14 probes: early/late IOR, IOE-only, same-rate retry, fallback, bad AT, clock mismatch, cleanup");
}
