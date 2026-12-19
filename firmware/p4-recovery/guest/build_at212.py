"""Relink the prepared Meck v0.9.2 TFT ESP-AT build. No port access."""
from pathlib import Path
import json, re, subprocess as sp, sys, hashlib
here=Path(__file__).resolve().parent
if sys.argv[4:] not in ([], ['--stream-test'], ['--r213'], ['--r214']):
    raise ValueError('unexpected build option')
src,build,out=map(lambda x:Path(x).resolve(),sys.argv[1:4])
def once(s,a,b):
    if s.count(a)!=1: raise ValueError(a)
    return s.replace(a,b)
sp.run([sys.executable,here/'meck.py',src,out],check=True)
(out/'r212.hpp').write_bytes((here/'r212.hpp').read_bytes())
r214 = '--r214' in sys.argv[4:]
r213 = r214 or '--r213' in sys.argv[4:]
if r213:
    import async213
    h=src/'components/meshcore/SerialC6WiFiInterface.h'
    (out/h.name).write_text(async213.header(h.read_text(encoding='utf8')),encoding='utf8')
    path=out/'r212.hpp'
    text=path.read_text().replace('R2.12','R2.13')
    text=once(text,'    for (unsigned poll=0;', '    // Allow F1 to settle after IOE before the first CMD52 read.\n    if (!(ioe & 2)) wait(10);\n    for (unsigned poll=0;')
    if r214:
        (out/'probe214.hpp').write_bytes((here/'probe214.hpp').read_bytes())
        text='#include "probe214.hpp"\n'+text.replace('R2.13','R2.14')
        text=once(text,'    if (!(ioe & 2)) {','''    if (!r214::settle(read,wait,ioe,ior)) return false;
    if (!(ioe & 2)) {''')
        text=once(text,'        if (bus.read(0,reg,&value))', '''        value=0; // IDF also copies this byte into the CMD52 read argument.
        if (bus.read(0,reg,&value))''')
    path.write_text(text)
commands=json.loads((build/'compile_commands.json').read_text())
def compile_one(name,s):
    item,=[c for c in commands if Path(c['file']).name==name]
    if r213:
        s=s.replace('R2.12','R2.13')
        if name=='esp_at.cpp': s=async213.driver(s)
        if name=='meck_app.cpp': s=async213.app(s)
        if name=='SerialC6WiFiInterface.cpp': s=async213.wifi(s)
    if r214:
        s=s.replace('R2.13','R2.14')
        if name=='esp_at.cpp':
            s=once(s,'r212::link([this](unsigned pass){','r214::probe([this](bool pass){')
            s=once(s,'if (!init_esp_at()) return false;', 'return init_esp_at();\n        }, [this](){')
            s=once(s,'return answered;\n        });','return answered;\n        }, [this](unsigned ms){delay_ms(ms);});')
        if name=='hardware_sdio.cpp':
            s=once(s,'    _freq_hz=freq_hz;', '''    if (at_card->real_freq_khz!=freq_hz || at_card->log_bus_width!=(narrow?0:2)) {
        printf("R2.14 SDIO unexpected actual_khz=%d log_width=%u\\n",
               (int)at_card->real_freq_khz,(unsigned)at_card->log_bus_width);
        return false;
    }
    _freq_hz=freq_hz;''')
            a=s.index('// Inserted inside Cpp_Bus_Driver')
            b=s.index('    bool Hardware_Sdio::wait_interrupt(',a)
            (out/'slot214.inc').write_text(s[a:b],encoding='utf8')
    p=out/name
    p.write_text(s,encoding='utf8')
    obj=p.with_suffix('.obj')
    cmd=item['command'].split(' -o ')[0]
    sp.run(cmd+f' -I"{Path(item["file"]).parent}" -o "{obj}" -c "{p}"',cwd=build,check=True)
    return '"'+obj.as_posix()+'" '
s=(out/'main.cpp').read_text(encoding='utf8')
s=once(s,'extern "C" void app_main(void)\n{',r'''
#if defined(CONFIG_MECK_C6_ESP_HOSTED_TEST) || MECK_BLE_ENABLED || !CONFIG_FREERTOS_TASK_CREATE_ALLOW_EXT_MEM || !CONFIG_SPIRAM_XIP_FROM_PSRAM
#error "Only TFT AT with external task stacks and PSRAM XIP"
#endif
// Redirect only the LVGL allocator. Keep FreeRTOS and SPI DMA internal.
constexpr unsigned lv_caps = MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT;
extern "C" void *__wrap_lv_malloc_core(size_t n) {
    return heap_caps_malloc(n, lv_caps);
}
extern "C" void *__wrap_lv_realloc_core(void *ptr, size_t n) {
    return heap_caps_realloc(ptr, n, lv_caps);
}
extern "C" void __wrap_lv_free_core(void *ptr) {
    heap_caps_free(ptr);
}
static void p4_budget(const char *phase) {
    constexpr unsigned caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA;
    printf("R2.12 %s internal=%u dma=%u largest=%u min=%u psram=%u\n",phase,
        (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT),
        (unsigned)heap_caps_get_free_size(caps),
        (unsigned)heap_caps_get_largest_free_block(caps),
        (unsigned)heap_caps_get_minimum_free_size(caps),
        (unsigned)heap_caps_get_free_size(MALLOC_CAP_SPIRAM));
}
extern "C" void app_main(void)
{
    p4_budget("AT-only");''')
s=once(s,'xTaskCreate(lvgl_ui_task, "lvgl_ui_task", 32 * 1024, NULL, 1, NULL)',
       'xTaskCreatePinnedToCoreWithCaps(lvgl_ui_task, "lvgl_ui_task", 32 * 1024, NULL, 1, NULL, tskNO_AFFINITY, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)')
for marker,phase in [('    if (ESP32C6_AT->begin() == false)','sdio'),('    meck_radio_attach();','radio'),('    meck_app_init();','mesh'),('    meck_ui_init();','ui'),('    meck_ui_show_home();','home')]:
    s=once(s,marker,'    p4_budget("'+phase+'");\n'+marker)
s=once(s,'if (ESP32C6_AT->begin() == false)','if (ESP32C6_AT->begin(SDMMC_FREQ_DEFAULT) == false)')
s=once(s,'    meck_ui_show_home();','    meck_ui_show_home();\n    p4_budget("after-home");')
# Application startup: no gauge configuration on a normal boot.
a=s.index('    // ',s.index('Sys_Status.bq27220.init_flag = true;'))
b=s.index('    // Register BQ27220 accessors',a)
assert 'set_design_capacity(1000)' in s[a:b] and 'set_sleep_current_threshold(50)' in s[a:b]
s=s[:a]+'''    if (Sys_Status.bq27220.init_flag) {
        Sys_Status.bq27220.init_flag = r212::gauge(*BQ27220, [](unsigned ms) {
            vTaskDelay(pdMS_TO_TICKS(ms));
        });
    }
''' + s[b:]
s=once(s,'    meck_ble_bind(ESP32C6_AT.get());',
       '    if (Sys_Status.esp32c6.init_flag) meck_ble_bind(ESP32C6_AT.get());')
objects=compile_one('main.cpp','#include "r212.hpp"\n'+s)
mesh=src/'components/meshcore'
s=(mesh/'meck_app.cpp').read_text(encoding='utf8')
a=s.index('    // 0. BQ27220 fuel gauge calibration.')
b=s.index('    // 1. NVS / DataStore',a)
s=s[:a]+'    // R2.12: the boot gauge check is read-only.\n'+s[b:]
a=s.index('            printf("meck_app_init: WiFi companion enabled')
b=s.index('        } else {',a)
s=s[:a]+'''            const char *ip=g_wifi_interface.getIP();
            printf("R2.12 WiFi server=%d ip_assigned=%d\\n",
                   g_wifi_interface.isEnabled(),
                   ip && *ip && strcmp(ip,"0.0.0.0")!=0);
'''+s[b:]
s=once(s,'meck_app_init: WiFi companion OFF (pref)\\n");',
       'R2.12 WiFi enabled_pref=%d credentials_present=%d\\n", g_node_prefs.wifi_enabled!=0, g_node_prefs.wifi_ssid[0]!=0);')
a=s.index('        printf("meck_app_init: WARNING',s.index('    // 8. Initialize WiFi'))
b=s.index('\n',a)
s=s[:a]+'        puts("R2.12 WiFi unavailable: no AT transport");'+s[b:]
# Once the SD is mounted, never reset the controller to recover TCP.
a=s.index('    if (g_wifi_recover_attempts >= 3)')
b=s.index('    g_wifi_interface.begin(g_c6_at);',a)
s=s[:a]+r"""    g_wifi_interface.forceDown();
    if (g_wifi_recover_attempts >= 3) return;
    ++g_wifi_recover_attempts;
    if (!g_c6_at->get_device_id()) {
        puts("R2.12 WiFi runtime AT check failed, shared SDMMC left running");
        return;
    }

"""+s[b:]
s=once(s,'enable failed after C6 reset','enable failed after AT check')
objects+=compile_one('meck_app.cpp',s)
s=(mesh/'SerialC6WiFiInterface.cpp').read_text(encoding='utf8')
# Never echo joining credentials on failure, even in debug builds.
s=once(s,'C6WIFI_LOG("atCmd: TX failed (C6 link wedged): %s", cmd);','C6WIFI_LOG("atCmd: TX failed (SDIO)");')
s=once(s,'C6WIFI_LOG("AT timeout: %s", cmd);','C6WIFI_LOG("AT timeout");')
s=once(s,'if (_at->send_packet(buf, n) == false)', 'if (n < 0 || (size_t)n >= sizeof(buf)) return false;\n    if (_at->send_packet(buf, n) == false)')
s=once(s,'C6WIFI_LOG(">> %s", cmd);','C6WIFI_LOG("AT sent");')
s=once(s,'C6WIFI_LOG("[C6] %s", line);','C6WIFI_LOG("unparsed response");')
if '--stream-test' in sys.argv[4:]:
    from wifi_stream import optimize
    s=optimize(s)
objects+=compile_one('SerialC6WiFiInterface.cpp',s)

bus=src/'components/cpp_bus_driver/src'
s=(bus/'chip/sdio/esp_at.cpp').read_text(encoding='utf8')
a=s.index('        // enable function 1',s.index('bool Esp_At::init_esp_at'))
b=s.index('    bool Esp_At::init_connect',a)
s=s[:a]+'''        return r212::function1(*_bus,[this](unsigned ms){delay_ms(ms);});
    }

'''+s[b:]
a=s.index('        if (Sdio_Guide::begin(freq_hz)')
b=s.index('    bool Esp_At::set_sleep',a)
s=s[:a]+r'''        // A second pass starts at card enumeration, not a second EN pulse.
        (void)freq_hz;
        const bool ok = r212::link([this](unsigned pass){
            _connect.status=true;
            _connect.error_count=0;
            _connect.receive_total_length_index=0;
            return Sdio_Guide::begin(pass ? SDMMC_FREQ_PROBING : SDMMC_FREQ_DEFAULT);
        }, [this](){
            if (!init_esp_at()) return false;
            // Do not assume a freshly enumerated device will repeat its banner.
            // Only the side-effect-free AT probe can be repeated here.
            const bool banner=init_connect();
            const bool answered=_connect.status && get_device_id();
            printf("R2.12 SDIO banner=%d AT_OK=%d\n",banner,answered);
            return answered;
        });
        p4_finish_probe(ok);
        _connect.status=ok;
        return ok;
    }

'''+s[b:]
a=s.index('    bool Esp_At::init_connect')
b=s.index('    bool Esp_At::get_device_id',a)
part=once(s[a:b],'uint8_t buffer_timeout_count','unsigned buffer_timeout_count')
part=once(part,'buffer_timeout_count > TRANSMIT_TIMEOUT_COUNT','buffer_timeout_count >= 160')
part=once(part,'_connect.status = false;', '// An absent banner alone is inconclusive.')
part=once(part,'if (assert_rx_new_packet_flag(flag) == true)',
          'if (flag == UINT32_MAX) { _connect.status=false; return false; }\n            if (assert_rx_new_packet_flag(flag) == true)')
s=s[:a]+part+s[b:]
a=s.index('    bool Esp_At::get_device_id')
b=s.index('    bool Esp_At::reconnect_esp_at',a)
part=once(s[a:b],'send_packet(buffer_cmd);','if (!send_packet(buffer_cmd)) return false;')
part=once(part,'if (assert_rx_new_packet_flag(flag) == true)',
          'if (flag == UINT32_MAX) return false;\n            if (assert_rx_new_packet_flag(flag) == true)')
part=part[:part.index('                buffer_timeout_count--;')]+part[part.index('                std::vector<uint8_t> buffer;'):]
s=s[:a]+part+s[b:]
objects+=compile_one('esp_at.cpp','#include "r212.hpp"\nnamespace Cpp_Bus_Driver { void p4_finish_probe(bool); }\n'+s)

s=(bus/'bus/sdio/hardware_sdio.cpp').read_text(encoding='utf8')
a=s.index('    bool Hardware_Sdio::begin(')
b=s.index('    bool Hardware_Sdio::wait_interrupt(',a)
s=s[:a]+(here/'sdio212.inc').read_text(encoding='utf8')+'\n'+s[b:]
objects+=compile_one('hardware_sdio.cpp','#include "soc/sdmmc_struct.h"\n#include "esp_pm.h"\n'+s)
link=json.loads(sp.check_output(['ninja','-t','compdb','-x','CXX_EXECUTABLE_LINKER__t-display-p4.2eelf_'],cwd=build))[0]
cmd=link['command'].split(' && ')[1].split(' -o t-display-p4.elf')[0]
compiler,args=cmd.split(' ',1)
args=once(args,(build/'t-display-p4.map').as_posix(),(out/'guest.map').as_posix()).replace('\\','/')
# Avoid pulling in the Hosted startup constructor via WHOLE_ARCHIVE.
args,n=re.subn(r'-Wl,--whole-archive\s+esp-idf/esp_hosted/libesp_hosted\.a\s+-Wl,--no-whole-archive','esp-idf/esp_hosted/libesp_hosted.a',args)
if n!=1 or ' -o ' in args: raise ValueError('unexpected link')
rsp=out/'link.rsp'
rsp.write_text('-Wl,--wrap=lv_malloc_core,--wrap=lv_realloc_core,--wrap=lv_free_core,--wrap=nvs_flash_init,--wrap=nvs_open,--wrap=nvs_flash_erase,--wrap=nvs_flash_deinit '+objects+args,encoding='utf8')
elf=out/'guest.elf'
sp.run([compiler,'@'+str(rsp),'-o',str(elf)],cwd=build,check=True)
sp.run([sys.executable,here/'verify_nvs.py',elf],check=True)
nm=sp.check_output(['riscv32-esp-elf-nm','-C',elf],text=True)
if 'esp_hosted_host_init' in nm or ' esp_hosted_init' in nm or 'Esp_At::begin(' not in nm:
    raise ValueError('wrong SDIO owner')
names={line.split()[-1] for line in nm.splitlines() if line.split()}
for name in ('lv_malloc_core','lv_realloc_core','lv_free_core'):
    if '__wrap_'+name not in names or name in names: raise ValueError(name)
app=out/'MECK092.bin'
sp.run([sys.executable,'-m','esptool','--chip','esp32p4','elf2image','--flash-mode','dio','--flash-freq','80m','--flash-size','16MB','--elf-sha256-offset','0xb0','--min-rev-full','100','--max-rev-full','199','-o',app,elf],check=True)
data=app.read_bytes()
if len(data)>0x7e0000 or hashlib.sha256(data[:-32]).digest()!=data[-32:]: raise ValueError('invalid guest')
print(len(data),data[-32:].hex())
