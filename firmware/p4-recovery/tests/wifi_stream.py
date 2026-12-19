"""Replay valid MeshCore streams through Meck's parser, with a fake SDIO source."""
from pathlib import Path
import subprocess as sp, tempfile,sys
mesh=Path(sys.argv[1])/'components/meshcore'
header=(mesh/'SerialC6WiFiInterface.h').read_text(encoding='utf8')
fields=header[header.index('    // State'):header.index('    void clearBuffers')]
fixture=r"""
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cstdio>
#include <vector>
#include <string>
#include <cassert>
#define MAX_FRAME_SIZE 172
#define C6WIFI_LOG(...) ((void)0)
namespace Cpp_Bus_Driver {
struct Esp_At {
    std::vector<uint8_t> data;
    uint32_t get_irq_flag(){return 1;}
    bool assert_rx_new_packet_flag(uint32_t f){return f==1;}
    void clear_irq_flag(uint32_t){}
    bool receive_packet(std::vector<uint8_t>& b){b=data;return true;}
};
}
struct SerialC6WiFiInterface {
    bool pollSDIO();
    void drainLines();
    void parseStreamFrames();
    void processLine(const char*,int){}
"""
test=r"""
std::string ipd(std::string s){return "+IPD,0,"+std::to_string(s.size())+":"+s;}
int run(int count,int chunk,int split,bool empty){
    Cpp_Bus_Driver::Esp_At at;
    SerialC6WiFiInterface w{};
    w._at=&at;
    std::string wire;
    for(int i=0;i<count;i++){
        wire+='<';wire+=char(172);wire+=char(0);
        wire+=std::string(172,char(10+i));
    }
    wire=split ? ipd(wire.substr(0,split))+ipd(wire.substr(split)) : ipd(wire);
    if(empty)wire=ipd("")+wire;
    for(size_t p=0;p<wire.size();p+=chunk){
        auto part=wire.substr(p,chunk);
        at.data.assign(part.begin(),part.end());
        assert(w.pollSDIO());w.drainLines();
    }
    for(int i=0;i<w._recv_queue_len;i++){
        auto &f=w._recv_queue[i];
        assert(f.len==172);
        for(auto c:f.buf)assert(c==10+i);
    }
    return w._recv_queue_len;
}
int main(){
    int n=run(8,2048,0,false);
    printf("8 frames, single IPD: %d/8\n",n);
    assert(run(1,1,77,false)==1);
#ifdef FIX
    assert(n==8);
    for(int chunk:{1,7,175,180,512,2048,4096})
      for(int split:{0,1,2,3,111,174,175,179,180,181,2048})
        for(bool empty:{false,true}) assert(run(16,chunk,split,empty)==16);
    puts("154 split/combined cases passed");
#else
    assert(n==1);
#endif
}
"""
with tempfile.TemporaryDirectory() as tmp:
    for root,flags in [(mesh,[]),(Path(sys.argv[2]),['-DFIX'])]:
        s=(root/'SerialC6WiFiInterface.cpp').read_text(encoding='utf8')
        def part(a,b):return s[s.index(a):s.index(b,s.index(a))]
        src=fixture+fields+'\n};\n'+part('bool SerialC6WiFiInterface::pollSDIO','bool SerialC6WiFiInterface::atCmd')+part('void SerialC6WiFiInterface::drainLines','void SerialC6WiFiInterface::processLine')+part('void SerialC6WiFiInterface::parseStreamFrames','bool SerialC6WiFiInterface::connectWiFi')+test
        cpp=Path(tmp)/'test.cpp'
        exe=cpp.with_suffix('.exe')
        cpp.write_text(src,encoding='utf8')
        sp.run(['g++','-std=c++17','-O2',*flags,str(cpp),'-o',str(exe)],check=True)
        sp.run([str(exe)],check=True)
