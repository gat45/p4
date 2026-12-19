"""Exercise the actual generated Esp_At::begin flow with scripted AT and F1."""
from pathlib import Path
import subprocess as sp
import sys
import tempfile

out = Path(sys.argv[1]).resolve()
source = (out/'esp_at.cpp').read_text(encoding='utf8')
start = source.index('    bool Esp_At::begin(')
end = source.index('    bool Esp_At::set_sleep', start)
code = r'''
#include "r212.hpp"
#include <cassert>
constexpr int SDMMC_FREQ_DEFAULT=20000, SDMMC_FREQ_PROBING=400;
constexpr int DEFAULT_CPP_BUS_DRIVER_VALUE=-1;
enum class Pin_Mode { OUTPUT };
enum class Pin_Status { PULLUP };
int edges=0, cleanup=0;
bool result=false;
void pulse(int){ ++edges; }
void p4_finish_probe(bool ok){result=ok;++cleanup;}
struct Sdio_Guide {
    int tries=0;
    bool begin(int32_t freq){
        assert(freq==(tries?400:20000));
        return ++tries<=2;
    }
};
struct Esp_At: Sdio_Guide {
    int _rst=-1;
    void (*_rst_callback)(int)=pulse;
    void pin_mode(int,Pin_Mode,Pin_Status){}
    void pin_write(int,int){}
    void delay_ms(int){}
    struct { bool status; int error_count, receive_total_length_index; } _connect{};
    int fail_f1=0, fail_at=0, bad_cmd53=0, probes=0;
    bool banner=false;
    bool begin(int32_t);
    bool init_esp_at(){return tries>fail_f1;}
    bool init_connect(){if(tries<=bad_cmd53) _connect.status=false; return banner;}
    bool get_device_id(){++probes;return tries>fail_at;}
};
''' + source[start:end] + r'''
int main(){
    for(int i=0;i<6;++i) {
        Esp_At device;
        edges=cleanup=0;
        if(i==1) device.fail_f1=1;
        if(i==2) device.bad_cmd53=1;
        if(i==3) device.fail_at=1;
        if(i==4) {device.banner=true;device.fail_at=2;}
        if(i==5) device.fail_f1=2;
        assert(device.begin(20000)==(i<4));
        assert(result==(i<4) && result==device._connect.status);
        assert(edges==3 && cleanup==1 && device.tries==(i?2:1));
        assert(device.probes==(i==5?0:i==3||i==4?2:1));
    }
    puts("PASS six AT cases, no repeated EN pulse, no false success on banner");
}
'''
with tempfile.TemporaryDirectory(dir=out) as tmp:
    path=Path(tmp)/'handshake.cpp'
    path.write_text(code, encoding='utf8')
    exe=path.with_suffix('.exe')
    sp.run([sys.argv[2],'-std=c++17','-static','-I',str(out),str(path),'-o',str(exe)],check=True)
    sp.run([str(exe)],check=True)
