"""Inject cut points into the disposable ESP-EMU copy, never into factory."""
from pathlib import Path
import sys

root=Path(sys.argv[1])
size=Path(sys.argv[2]).stat().st_size
assert 65536<size<(0xd80000 if sys.argv[3:]==['--sd'] else 0xd0000)
def change(path, edits):
    text=path.read_text(encoding="utf8")
    for anchor,new in edits:
        if text.count(anchor)!=1:
            raise ValueError(anchor)
        text=text.replace(anchor,new)
    path.write_text(text,encoding="utf8")

change(root/'storage.hpp',[
    ('  if (esp_ota_begin(part,size,&handle)', '  pause_at(1);\n  if (esp_ota_begin(part,size,&handle)'),
    ('  for (size_t offset=0; offset<size;)', '  pause_at(2);\n  for (size_t offset=0; offset<size;)'),
    ('    if (offset%65536==0)', '    if (offset==65536) pause_at(3);\n    if (offset==size) pause_at(4);\n    if (offset%65536==0)'),
    ('  const auto *journal=Journal();','  pause_at(5);\n  const auto *journal=Journal();'),
    ('  SetProgress("Image verifiee. Demarrage manuel.",100);',
     '  pause_at(10);\n  SetProgress("Image verifiee. Demarrage manuel.",100);')])
change(root/'main.cpp',[
    ('  _lock_acquire(&g_lvgl_lock);\n  lv_label_set_text(g_progress_label, text);',
     '  printf("TEST progress %s %d\\n",text,pct); return;\n  lv_label_set_text(g_progress_label, text);'),
    ('#include "storage.hpp"', '''
static int requested;
void pause_at(int n) {
    if (requested!=n) return;
    printf("CUT READY %d\\n", n);
    fflush(stdout);
    for (;;) vTaskDelay(pdMS_TO_TICKS(100));
}
#include "storage.hpp"
bool Output(cpp_bus_driver::Xl95x5::Pin pin,uint8_t level);
void test_install(int point) {
    requested=point;
    const auto *src=esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_ANY, "mesh_fs");
    constexpr size_t n=GUEST_BYTES;
    void *data=heap_caps_malloc(n,MALLOC_CAP_SPIRAM);
    if (!src || !data || esp_partition_read(src,0,data,n)!=ESP_OK) abort();
    FILE *f=fmemopen(data,n,"rb");
    if (!f || !Install(f,n)) { puts("TEST install failed"); return; }
    fclose(f);
    free(data);
    esp_image_metadata_t meta{};
    uint8_t digest[32];
    bool ok=Inspect(Active(),meta,digest);
    printf("TEST install %s bytes=%lu\\n",ok ? "verified" : "corrupt",
           (unsigned long)meta.image_len);
}
void test_resume() {
    using namespace lilygo_device_driver::t_display_p4::gpio::xl9535;
    auto &driver=lilygo_device_driver::TDisplayP4Driver::GetInstance();
    bool mounted=Output(kSdPowerEn,0);
    if (mounted) {
        vTaskDelay(pdMS_TO_TICKS(50));
        mounted=driver.InitSdmmc("/sdcard");
    }
    auto result=mounted ? ResumePartial() : ResumeResult::Blocked;
    printf("TEST resume mounted=%d result=%d\\n",int(mounted),int(result));
}
'''.replace('GUEST_BYTES',str(size))),
    ('      if (strcmp(line, "list")', '''      if (!strcmp(line,"resume")) {
        test_resume();
      } else if (strncmp(line, "cut",3)==0) {
        test_install(atoi(line+3));
      } else if (strcmp(line, "list")'''),
])

if sys.argv[3:]==['--sd']:
    main=root/'main.cpp'
    source=main.read_text(encoding="utf8")
    a=source.index('    const auto *src=esp_partition_find_first')
    b=source.index('    esp_image_metadata_t meta{};',a)
    main.write_text(source[:a]+'''    using namespace lilygo_device_driver::t_display_p4::gpio::xl9535;
    auto &driver=lilygo_device_driver::TDisplayP4Driver::GetInstance();
    if (!Output(kSdPowerEn,0)) {
        puts("SD power failed"); return;
    }
    vTaskDelay(pdMS_TO_TICKS(50));
    if (!driver.InitSdmmc("/sdcard")) {
        puts("SD mount failed"); return;
    }
    puts("SD mounted");
    std::string path=std::string(kFirmwareDir)+"/new.bin";
    if (point==9) {
        DIR *dir=opendir(kFirmwareDir);
        if (!dir) abort();
        path.clear();
        while (auto *e=readdir(dir)) {
            std::string name=e->d_name;
            if (name.size()==73 && name.find("save-")==0 && name.substr(69)==".bin")
                path=std::string(kFirmwareDir)+"/"+name;
        }
        closedir(dir);
        if (path.empty()) { puts("SD no backup"); return; }
    }
    struct stat st{};
    FILE *f=fopen(path.c_str(),"rb");
    if (!f || stat(path.c_str(),&st) || !Install(f,st.st_size)) {
        puts("TEST install failed"); return;
    }
    fclose(f);
'''+source[b:],encoding='utf8')
    change(root/'storage.hpp',[
        ('  if (ok) ok=fflush(out)==0;', '  pause_at(6);\n  if (ok) ok=fflush(out)==0;'),
        ('  if(rename(tmp.c_str()', '  pause_at(7);\n  if(rename(tmp.c_str()'),
        ('  if(rename(tmp.c_str(),path.c_str())!=0) return false;', '  if(rename(tmp.c_str(),path.c_str())!=0) return false;\n  pause_at(8);')])
