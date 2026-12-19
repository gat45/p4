#include <cassert>
#include <vector>
#include <cstdint>
#include <cstring>
#include <cstdio>
using std::size_t;
#define assert_log(...) ((void)0)
struct Bus {
    std::vector<uint8_t>* data;
    unsigned offset=0;
    bool read(int,uint32_t,uint8_t* dst,size_t count){
        assert(dst==data->data()+offset && offset+count<=data->size());
        assert((count%4)==0);
        memset(dst,0xab,count);
        offset+=count;
        return true;
    }
    bool read_block(int f,uint32_t a,uint8_t* dst,size_t n){return read(f,a,dst,n);}
};
struct Esp_At {
    enum class Cmd{SLAVE_CMD53_END_ADDR=0x1f800};
    struct { bool status=true; uint32_t receive_total_length_index=0; } _connect;
    static constexpr int MAX_TRANSMIT_BLOCK_BUFFER_SIZE=512;
    Bus* _bus;
    uint32_t n=0;
    uint32_t get_rx_data_length(){return n;}
    void assert_connect_count(int){}
    bool receive_packet(std::vector<uint8_t>&);
};
#include "rx_body.inc"
int main(){
    for(unsigned n=1;n<=4097;n++){
        std::vector<uint8_t> v;
        Bus bus{&v};
        Esp_At at;at._bus=&bus;at.n=n;
        assert(at.receive_packet(v));
        assert(bus.offset==(n+3u)/4*4 && v.size()==n && at._connect.receive_total_length_index==n);
        for(auto c:v)assert(c==0xab);
    }
    puts("PASS 4097 CMD53 lengths: aligned storage, exact payload and counters");
}
