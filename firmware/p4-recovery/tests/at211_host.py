"""Exercise generated Meck functions with mock SDIO and allocator APIs."""
from pathlib import Path
import subprocess as sp
import sys
import tempfile

root=Path(sys.argv[1]).resolve()
s=(root/'esp_at.cpp').read_text(encoding='utf8')
start=s.index('    bool Esp_At::init_esp_at')
sdio=s[start:s.index('    bool Esp_At::init_connect',start)]
s=(root/'main.cpp').read_text(encoding='utf8')
alloc=s[s.index('constexpr unsigned lv_caps'):s.index('static void p4_budget')]
code=r'''
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
constexpr int MALLOC_CAP_SPIRAM=4, MALLOC_CAP_8BIT=2;
void *heap_caps_malloc(size_t n,unsigned c){ assert(c==6); return malloc(n); }
void *heap_caps_realloc(void *p,size_t n,unsigned c){ assert(c==6); return realloc(p,n); }
void heap_caps_free(void *p){free(p);}
#define assert_log(...) ((void)0)
struct Bus {
 int polls=0, failed=0, waits=0, after=0, reject=-1;
 uint8_t reg[512]{};
 bool read(int fn,unsigned addr,uint8_t *v){
   assert(!fn && addr<512);
   if(addr==3){
     ++polls;
     if(polls<=failed) return false;
     *v=polls>after?2:0;
   } else *v=reg[addr];
   return true;
 }
 bool write(int fn,unsigned addr,uint8_t v){
   assert(!fn && addr!=3 && addr<512);
   if((int)addr==reject) return false;
   reg[addr]=v;
   return true;
 }
};
struct Esp_At {
 Bus *_bus;
 enum class Cmd { SD_IO_CCCR_BLKSIZEL=16, SD_IO_CCCR_BLKSIZEH=17 };
 void delay_ms(int ms){assert(ms==10 || ms==100);_bus->waits+=ms;}
 bool init_esp_at();
};
''' + alloc + sdio + r'''
int main(){
 Bus bus;
 Esp_At at{&bus};
 bus.reg[2]=4; bus.reg[4]=8;
 bus.failed=2; bus.after=5;
 assert(at.init_esp_at() && bus.polls==6 && bus.waits==260);
 assert(bus.reg[2]==6 && bus.reg[4]==11 && bus.reg[0x111]==2 && bus.reg[17]==2);
 bus=Bus{}; bus.failed=8;
 assert(at.init_esp_at() && bus.polls==9 && bus.waits==890);
 bus=Bus{}; bus.failed=100;
 assert(!at.init_esp_at() && bus.polls==10 && bus.reg[4]==0);
 bus=Bus{}; bus.after=101;
 assert(!at.init_esp_at() && bus.polls==100 && bus.waits==1900 && bus.reg[4]==0);
 bus=Bus{}; bus.reject=0x111;
 assert(!at.init_esp_at() && bus.polls==10);
 bus=Bus{}; bus.reject=2; assert(!at.init_esp_at() && !bus.polls);
 auto p=(char*)__wrap_lv_malloc_core(64); assert(p); p[0]=42;
 p=(char*)__wrap_lv_realloc_core(p,512); assert(p && p[0]==42);
 __wrap_lv_free_core(p);
 puts("PASS 8 IOR errors then success, SDIO delayed ready, bounded errors, timeout, write failure, LVGL caps and realloc");
}
'''
with tempfile.TemporaryDirectory(dir=root) as tmp:
    test=Path(tmp)/'test.cpp'
    test.write_text(code,encoding='utf8')
    exe=test.with_suffix('.exe')
    sp.run([sys.argv[2],'-std=c++17','-static',test,'-o',exe],check=True)
    sp.run([exe],check=True)
