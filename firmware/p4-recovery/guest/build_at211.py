"""Relink the prepared Meck v0.9.2 TFT ESP-AT build. No port access."""
from pathlib import Path
import json, re, subprocess as sp, sys, hashlib
here=Path(__file__).resolve().parent
src,build,out=map(lambda x:Path(x).resolve(),sys.argv[1:])
def once(s,a,b):
    if s.count(a)!=1: raise ValueError(a)
    return s.replace(a,b)
sp.run([sys.executable,here/'meck.py',src,out],check=True)
commands=json.loads((build/'compile_commands.json').read_text())
def compile_one(name,s):
    item,=[c for c in commands if Path(c['file']).name==name]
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
    printf("R2.11 %s internal=%u dma=%u largest=%u min=%u psram=%u\n",phase,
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
s=once(s,'if (ESP32C6_AT->begin() == false)','if (ESP32C6_AT->begin(SDMMC_FREQ_PROBING) == false)')
s=once(s,'    meck_ui_show_home();','    meck_ui_show_home();\n    p4_budget("after-home");')
objects=compile_one('main.cpp',s)
bus=src/'components/cpp_bus_driver/src'
s=(bus/'chip/sdio/esp_at.cpp').read_text(encoding='utf8')
a=s.index('        // enable function 1',s.index('bool Esp_At::init_esp_at'))
b=s.index('        if (_bus->write(0, static_cast<uint32_t>(Cmd::SD_IO_CCCR_BLKSIZEL)',a)
s=s[:a]+r'''        // A failed IOR read can persist until the enable sequence is repeated.
        // Retry only the idempotent CCCR setup, never an AT command.
        for (unsigned round = 0; round < 10; ++round) {
            if (round) delay_ms(100);
            uint8_t enabled = 0;
            if (!_bus->read(0, 2, &enabled) ||
                !_bus->write(0, 2, static_cast<uint8_t>(enabled | 2))) {
                printf("R2.11 SDIO IOE failed round=%u\n",round+1);
                continue;
            }
            for (unsigned poll = 0; poll < 10; ++poll) {
                delay_ms(10);
                uint8_t status = 0;
                if (!_bus->read(0, 3, &status)) {
                    printf("R2.11 SDIO IOR failed round=%u\n",round+1);
                    break;
                }
                if (!(status & 2)) continue;
                uint8_t irq = 0;
                if (!_bus->read(0, 4, &irq) ||
                    !_bus->write(0, 4, static_cast<uint8_t>(irq | 3)) ||
                    !_bus->write(0, 0x10, 0) || !_bus->write(0, 0x11, 2) ||
                    !_bus->write(0, 0x110, 0) || !_bus->write(0, 0x111, 2)) {
                    printf("R2.11 SDIO block/IRQ failed round=%u\n",round+1);
                    break;
                }
                printf("R2.11 SDIO F1 ready=1 round=%u poll=%u\n",round+1,poll+1);
                return true;
            }
        }
        printf("R2.11 SDIO F1 ready=0 exhausted\n");
        return false;
    }

'''+s[s.index('    bool Esp_At::init_connect',b):]
a=s.index('    bool Esp_At::begin(')
b=s.index('    bool Esp_At::set_sleep',a)
assert s[a:b].count('return false;')==4
s=s[:a]+s[a:b].replace('return false;', '_connect.status = false; return false;')+s[b:]
a=s.index('    bool Esp_At::init_connect')
b=s.index('\n    }',a)
part=once(s[a:b],'uint8_t buffer_timeout_count','unsigned buffer_timeout_count')
part=once(part,'buffer_timeout_count > TRANSMIT_TIMEOUT_COUNT','buffer_timeout_count >= 500')
# get_irq_flag returns -1 on a failed CMD53. Never acknowledge it as data.
part=once(part,'if (assert_rx_new_packet_flag(flag) == true)',
          'if (flag != UINT32_MAX && assert_rx_new_packet_flag(flag) == true)')
s=s[:a]+part+s[b:]
objects+=compile_one('esp_at.cpp',s)
s=(bus/'bus/sdio/hardware_sdio.cpp').read_text(encoding='utf8')
s=once(s,'        sdmmc_slot_config.width = _width;',"""        sdmmc_slot_config.width = _width;
        sdmmc_slot_config.flags |= SDMMC_SLOT_FLAG_INTERNAL_PULLUP;""")
a=s.index('        else if ((freq_hz != SDMMC_FREQ_DEFAULT)')
b=s.index('        assert_log',a)
assert s[a:b].count(' ||')==4
s=s[:a]+s[a:b].replace(' ||',' &&')+s[b:]
a=s.index('        assert = sdmmc_host_init_slot')
b=s.index('        if (_sdio_handle',a)
s=s[:a]+once(s[a:b],'// return false;', 'return false;')+s[b:]
s=once(s,'        _freq_hz = freq_hz;',r'''        printf("R2.11 SDIO requested_khz=%d actual_khz=%d\n", (int)freq_hz, (int)_sdio_handle->real_freq_khz);
        _freq_hz = freq_hz;''')
objects+=compile_one('hardware_sdio.cpp',s)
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
