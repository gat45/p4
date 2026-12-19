"""R2.13 overlays for Meck 0.9.2 TFT AT. Only the two WiFi users are rebuilt."""
from pathlib import Path
from wifi_stream import optimize

def change(s,a,b):
    if s.count(a)!=1: raise ValueError(a)
    return s.replace(a,b)

def header(s):
    s=change(s,'    void enable() override;', '''    void enable() override;
    void service();
    bool idle() const { return phase==Off; }''')
    a=s.index('    // AT command helpers')
    b=s.index('    // State',a)
    return s[:a]+'''    enum Stage : uint8_t { Off,Station,Query,Join,Address,Mux,Server,Online,
                           Prompt,Payload,Cleanup,Leave };
    Stage phase=Off;
    uint32_t since=0, delayMs=0, timeoutMs=0;
    uint8_t retries=0, ipChecks=0, rxHead=0, txHead=0;
    bool wanted=false, waiting=false, sameNetwork=false, confirmed=false;
    bool stopping=false, discard=false;
    void step(Stage next,uint32_t pause=0);
    void dropClient();
    bool pollSDIO();
    void drainLines();
    void processLine(const char*,int);
    void parseStreamFrames();
''' +s[b:]

def wifi(s):
    s=optimize(s)
    a=s.index('bool SerialC6WiFiInterface::atCmd')
    b=s.index('// Byte-level SDIO parser',a)
    s=s[:a]+'''extern int meckTrySend(Cpp_Bus_Driver::Esp_At*,const char*,size_t);

'''+s[b:s.index('// WiFi + server setup')]
    s=change(s,'_recv_queue[_recv_queue_len]', '_recv_queue[(rxHead+_recv_queue_len)%FRAME_QUEUE_SIZE]')
    s=change(s,'if (_stream_len < (int)sizeof(_stream_buf)) {','if (!discard && _stream_len < (int)sizeof(_stream_buf)) {')
    s=change(s,'_client_id = strtol(p, (char**)&p, 10);','int source = strtol(p, (char**)&p, 10);')
    s=change(s,'_ipd_remain = data_len;', '''discard = _client_connected && _client_id != source;
            if (!discard) _client_id=source;
            _ipd_remain = data_len;''')
    s=change(s,'// AT response codes',r'''// Query the current network before deciding whether a join is needed.
    if (!strncmp(line,"+CWJAP:\"",8)) {
        const size_t n=strlen(_ssid);
        sameNetwork = len>=int(n+9) && !memcmp(line+8,_ssid,n) && line[8+n]=='"';
        return;
    }
    // AT response codes''')
    s=change(s,'if (strcmp(line, "SEND OK") == 0) {','if (strcmp(line, "SEND OK") == 0) {\n        confirmed=true;')
    s=change(s,'C6WIFI_LOG("SEND FAIL");','_got_error=true; C6WIFI_LOG("SEND FAIL");')
    s=change(s,'_client_connected = false;\n        _ip_addr', 'dropClient();\n        _ip_addr')
    s=change(s,'if (strcmp(evt, "CONNECT") == 0) {','if (strcmp(evt, "CONNECT") == 0) {\n                if (_client_connected && id!=_client_id) return;')
    s=change(s,'if (id == _client_id) {','if (id == _client_id) {\n                    dropClient();')
    s=change(s,'_at->clear_irq_flag(flag);','if (!_at->clear_irq_flag(flag)) return false;')
    a=s.index('    // Log anything else')
    b=s.index('void SerialC6WiFiInterface::parseStreamFrames()',a)
    s=s[:a]+'    // Never log arbitrary AT echoes.\n}\n\n'+s[b:]
    return s+Path(__file__).with_name('wifi213.inc').read_text()

def app(s):
    a=s.index('// ---- Deferred WiFi enable')
    b=s.index('extern "C" bool meck_wifi_is_enabled',a)
    s=s[:a]+'''static int g_wifi_pending_action = 0;
extern "C" void meck_wifi_set_enabled(bool enabled) {
    __atomic_store_n(&g_wifi_pending_action, enabled ? 1 : -1, __ATOMIC_RELEASE);
}
''' +s[b:]
    a=s.index('// ---- C6 SDIO link-wedge recovery')
    b=s.index('// ---- Web reader:',a)
    s=s[:a]+'''static void meck_apply_pending_wifi() {
    if (!g_c6_at) return;
    int action=__atomic_exchange_n(&g_wifi_pending_action,0,__ATOMIC_ACQ_REL);
    if (action > 0) {
        g_wifi_interface.setCredentials(g_node_prefs.wifi_ssid,g_node_prefs.wifi_password);
        g_wifi_interface.enable();
    } else if (action < 0) g_wifi_interface.disable();
    g_wifi_interface.service();
}

'''+s[b:]
    s=change(s,'        meck_wifi_check_recovery();','')
    s=change(s,'    if (!g_web_req_pending) return;', '''    if (!g_web_req_pending) return;
    if (!g_wifi_interface.idle()) {
        g_wifi_interface.disable();
        return;
    }''')
    a=s.index('            const char *ip=g_wifi_interface.getIP();')
    b=s.index('        } else {',a)
    s=change(s,'        meck_apply_pending_wifi();',r'''        static int64_t lastLoop=0, lastReport=0, maxLoop=0, maxWifi=0;
        const int64_t beforeWifi=esp_timer_get_time();
        if (lastLoop && beforeWifi-lastLoop>maxLoop) maxLoop=beforeWifi-lastLoop;
        lastLoop=beforeWifi;
        meck_apply_pending_wifi();
        const int64_t cost=esp_timer_get_time()-beforeWifi;
        if (cost>maxWifi) maxWifi=cost;
        if (beforeWifi-lastReport>=60000000) {
            printf("R2.13 WiFi loop_peak_us=%lld service_peak_us=%lld dma_largest=%u stack_min=%u\n",
                   (long long)maxLoop,(long long)maxWifi,
                   (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL|MALLOC_CAP_DMA),
                   (unsigned)uxTaskGetStackHighWaterMark(nullptr));
            lastReport=beforeWifi; maxLoop=maxWifi=0;
        }''')
    return s[:a]+'            puts("R2.13 WiFi join scheduled");\n'+s[b:]

def driver(s):
    # Exclusive AT owner: other callers (boot, web reader) keep original semantics.
    # CMD53 byte reads are rounded up to a word. Hide padding from the parser.
    start=s.index('bool Esp_At::receive_packet(std::vector')
    end=s.index('bool Esp_At::receive_packet(uint8_t',start)
    rx=change(s[start:end], 'data.resize(buffer_lenght);',
              '''const size_t valid=buffer_lenght;
        data.resize((valid+3u)&~size_t(3));''')
    rx=change(rx, 'assert_connect_count(-1);','data.resize(valid);\n        assert_connect_count(-1);')
    s=s[:start]+rx+s[end:]
    a=s.index('    bool Esp_At::send_packet(const char *data')
    b=s.index('    bool Esp_At::send_packet(const std::string',a)
    part=change(s[a:b],'            buffer_timeout_count++;','''            if (meckSinglePass) { meckNoCredit=true; return false; }
            buffer_timeout_count++;''')
    return s[:a]+'''    static bool meckSinglePass=false, meckNoCredit=false;
'''+part+s[b:]+'''
int meckTrySend(Cpp_Bus_Driver::Esp_At *at,const char *data,size_t len) {
    using namespace Cpp_Bus_Driver;
    meckSinglePass=true;
    meckNoCredit=false;
    bool sent=at->send_packet(data,len);
    meckSinglePass=false;
    return sent ? 1 : (meckNoCredit ? 0 : -1);
}
'''
