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
static void p4_budget(const char *phase) {
    constexpr unsigned caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA;
    printf("R2.9 %s internal=%u dma=%u largest=%u min=%u psram=%u\n",phase,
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
objects=compile_one('main.cpp',s)
bus=src/'components/cpp_bus_driver/src'
s=(bus/'chip/sdio/esp_at.cpp').read_text(encoding='utf8')
a=s.index('        if (_bus->write(0, static_cast<uint32_t>(Cmd::SD_IO_CCCR_FN_READY)')
b=s.index('        // enable interrupts',a)
s=s[:a]+r'''        // CCCR IORx is status. Wait for function 1 before CMD53.
        uint8_t ready = 0;
        for (unsigned attempt = 0; attempt < 100; ++attempt) {
            if (!_bus->read(0, static_cast<uint32_t>(Cmd::SD_IO_CCCR_FN_READY), &ready))
                return false;
            if (ready & 0x02) break;
            delay_ms(10);
        }
        if (!(ready & 0x02)) {
            puts("R2.9 SDIO function 1 not ready");
            return false;
        }
'''+s[b:]
s=once(s,'static_cast<uint32_t>(0x210), 2)','static_cast<uint32_t>(0x211), 2)')
objects+=compile_one('esp_at.cpp',s)
link=json.loads(sp.check_output(['ninja','-t','compdb','-x','CXX_EXECUTABLE_LINKER__t-display-p4.2eelf_'],cwd=build))[0]
cmd=link['command'].split(' && ')[1].split(' -o t-display-p4.elf')[0]
compiler,args=cmd.split(' ',1)
args=once(args,(build/'t-display-p4.map').as_posix(),(out/'guest.map').as_posix()).replace('\\','/')
# Avoid pulling in the Hosted startup constructor via WHOLE_ARCHIVE.
args,n=re.subn(r'-Wl,--whole-archive\s+esp-idf/esp_hosted/libesp_hosted\.a\s+-Wl,--no-whole-archive','esp-idf/esp_hosted/libesp_hosted.a',args)
if n!=1 or ' -o ' in args: raise ValueError('unexpected link')
rsp=out/'link.rsp'
rsp.write_text('-Wl,--wrap=nvs_flash_init,--wrap=nvs_open,--wrap=nvs_flash_erase,--wrap=nvs_flash_deinit '+objects+args,encoding='utf8')
elf=out/'guest.elf'
sp.run([compiler,'@'+str(rsp),'-o',str(elf)],cwd=build,check=True)
sp.run([sys.executable,here/'verify_nvs.py',elf],check=True)
nm=sp.check_output(['riscv32-esp-elf-nm','-C',elf],text=True)
if 'esp_hosted_host_init' in nm or ' esp_hosted_init' in nm or 'Esp_At::begin(' not in nm:
    raise ValueError('wrong SDIO owner')
app=out/'MECK092.bin'
sp.run([sys.executable,'-m','esptool','--chip','esp32p4','elf2image','--flash-mode','dio','--flash-freq','80m','--flash-size','16MB','--elf-sha256-offset','0xb0','--min-rev-full','100','--max-rev-full','199','-o',app,elf],check=True)
data=app.read_bytes()
if len(data)>0x7e0000 or hashlib.sha256(data[:-32]).digest()!=data[-32:]: raise ValueError('invalid guest')
print(len(data),data[-32:].hex())
