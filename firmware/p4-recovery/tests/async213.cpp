// Real generated WiFi implementation, simulated SDIO and clock.
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <string>
#include <vector>
#include <cstring>
static uint32_t clockMs=0xfffffff0;
unsigned long millis(){return clockMs;}
namespace Cpp_Bus_Driver {
struct Esp_At {
    std::string in, last;
    int credit=1, sends=0;
    uint32_t get_irq_flag(){return !in.empty();}
    bool assert_rx_new_packet_flag(uint32_t f){return f==1;}
    bool clear_irq_flag(uint32_t){return true;}
    bool receive_packet(std::vector<uint8_t>& v){
        v.assign(in.begin(),in.end());in.clear();return true;
    }
};
}
int meckTrySend(Cpp_Bus_Driver::Esp_At *a,const char *p,size_t n){
    if (a->credit==1) {a->last.assign(p,n);a->sends++;}
    return a->credit;
}
#include "SerialC6WiFiInterface.cpp"
struct Fixture {
    Cpp_Bus_Driver::Esp_At bus;
    SerialC6WiFiInterface wifi;
    Fixture(){wifi.begin(&bus);wifi.setCredentials("test","p,q");wifi.enable();}
    void tick(std::string s="",unsigned delta=10) {
        bus.in=s;bus.last.clear();clockMs+=delta;wifi.service();
    }
    void command(const std::string& expected) {
        tick();assert(bus.last==expected+"\r\n");
    }
    void init(bool reuse=true) {
        command("AT+CWMODE=1");tick("OK\r\n");
        tick("",200);assert(bus.last=="AT+CWJAP?\r\n");
        tick(reuse?"+CWJAP:\"test\",\"00\"\r\nOK\r\n":"+CWJAP:\"other\",\"00\"\r\nOK\r\n");
        if(!reuse){
            command("AT+CWJAP=\"test\",\"p\\,q\"");
            for(int i=0;i<1400;i++){tick();assert(bus.last.empty());}
            tick("WIFI GOT IP\r\nOK\r\n");tick("",500);
        } else tick();
        assert(bus.last=="AT+CIFSR\r\n");
        tick("+CIFSR:STAIP,\"192.0.2.1\"\r\nOK\r\n");
        command("AT+CIPMUX=1");tick("OK\r\n");
        command("AT+CIPSERVER=1,5000");tick("OK\r\n0,CONNECT\r\n");
        assert(wifi.isEnabled() && wifi.isConnected() && wifi.isWiFiConnected());
    }
};
int main(){
    for(int chunk:{1,7,175,180,512,2048,4096})
      for(int split:{0,1,2,3,111,174,175,179,180,181,2048})
        for(bool empty:{false,true}){
            Fixture x;x.init();
            std::string raw;
            for(int i=0;i<16;++i)raw+=std::string("<\xac\0",3)+std::string(172,i);
            auto packet=[](std::string v){return "+IPD,0,"+std::to_string(v.size())+":"+v;};
            auto wire=split ? packet(raw.substr(0,split))+packet(raw.substr(split)) : packet(raw);
            if(empty)wire=packet("")+wire;
            for(size_t p=0;p<wire.size();p+=chunk)x.tick(wire.substr(p,chunk));
            uint8_t bytes[172];
            for(int i=0;i<16;i++){
                assert(x.wifi.checkRecvFrame(bytes)==172);
                for(auto b:bytes)assert(b==i);
            }
        }
    puts("PASS 154 combined and split streams");
    Fixture f; f.init();
    uint8_t b[172];
    for(int round=0;round<4;round++){
        std::string frames;
        for(int i=0;i<16;i++) frames+=std::string("<\xac\0",3)+std::string(172,i+round);
        f.tick("+IPD,0,0:+IPD,0,"+std::to_string(frames.size())+":"+frames);
        for(int i=0;i<16;i++){
            assert(f.wifi.checkRecvFrame(b)==172);
            for(auto v:b)assert(v==i+round);
            assert(f.wifi.writeFrame(b,172)==172);
        }
        assert(!f.wifi.writeFrame(b,172));
        for(int i=0;i<16;i++){
            f.tick();f.command("AT+CIPSEND=0,175"); f.tick("OK\r\n>");
            f.tick();assert(f.bus.last==std::string(">\xac\0",3)+std::string(172,i+round));
            f.tick("Recv 175 bytes\r\n");assert(f.bus.last.empty());
            f.tick("SEND OK\r\n");
        }
    }
    f.wifi.disable();f.tick();f.command("AT+CIPSERVER=0");f.tick("OK\r\n");
    f.command("AT+CWQAP");f.tick("OK\r\n");assert(f.wifi.idle());
    Fixture other;other.init(false);
    assert(other.wifi.writeFrame(b,1)==1);
    other.tick();other.command("AT+CIPSEND=0,4");other.tick(">");other.tick();
    other.tick("SEND FAIL\r\n");assert(!other.wifi.isEnabled());
    int sent=other.bus.sends;
    other.tick();assert(other.bus.sends==sent);
    Fixture stalled;stalled.bus.credit=0;
    for(int i=0;i<90;i++)stalled.tick();
    assert(stalled.bus.sends==0);
    stalled.bus.credit=1;stalled.command("AT+CWMODE=1");
    stalled.tick("",3000);assert(!stalled.wifi.isEnabled());
    Fixture dropped;dropped.init();dropped.tick("WIFI DISCONNECT\r\n");
    assert(!dropped.wifi.isEnabled() && !*dropped.wifi.getIP());
    Fixture bad;bad.init();bad.wifi.writeFrame(b,1);
    bad.tick();bad.command("AT+CIPSEND=0,4");bad.tick(">");
    bad.bus.credit=-1;bad.tick();assert(!bad.wifi.isEnabled());
    puts("PASS async join, wrap, 64 RX/TX, no credit, timeout, disconnect, send failures");
}
