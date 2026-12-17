"""Only applied to the disposable factory source copy by r2_test_build.py."""
from pathlib import Path
import sys

root=Path(sys.argv[1])
def change(name, edits):
    path=root/name
    text=path.read_text(encoding="utf8")
    for anchor,new in edits:
        assert text.count(anchor)==1, anchor
        text=text.replace(anchor,new)
    path.write_text(text,encoding="utf8")

change('main.cpp',[
    ('#include "storage.hpp"', 'int test_case;\n#include "storage.hpp"'),
    ('      if (strcmp(line, "list")','''      if (!strncmp(line,"ticket",6)) {
        test_case=atoi(line+6);
        if (test_case>=1 && test_case<=7) StartBoot();
      } else if (strcmp(line, "list")'''),
    ('  puts("R2: recovery entered");','''  puts("R2: recovery entered");
  if (esp_reset_reason()==ESP_RST_SW) puts("EMU ONLY software reset returned");''')])
change('storage.hpp',[
    ('  t.crc=esp_rom_crc32_le(', '''  // For T05/T06 recompute CRC over the modified payload.
  if(test_case==5) t.size++;
  if(test_case==6) t.digest[0]^=1;
  t.crc=esp_rom_crc32_le('''),
    ('  t.commit=R2_ARMED;', '''  t.commit=R2_ARMED;
  if(test_case==2) t.crc^=1;
  if(test_case==3) t.commit|=0xffff0000u;
  if(test_case==4) t.commit=0;
  printf("EMU ONLY ticket=%d crc=%08lx marker=%08lx size=%lu first=%02x\\n",
         test_case,(unsigned long)t.crc,(unsigned long)t.commit,(unsigned long)t.size,t.digest[0]);'''),
    ('      esp_ota_set_boot_partition(part)!=ESP_OK) return false;',
     '      esp_ota_set_boot_partition(test_case==7 ? esp_ota_get_running_partition() : part)!=ESP_OK) return false;')])
