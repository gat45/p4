"""Apply LilyGO overlay to a dedicated HarryNN0814 SDK checkout."""
from pathlib import Path
import shutil, subprocess, sys
here=Path(__file__).resolve().parent
sdk=Path(sys.argv[1]).resolve()
rev="1e448e1b183d9f2cc4c5896a4c6778554bb06b93"
if subprocess.check_output(["git","-C",str(sdk),"rev-parse","HEAD"],text=True).strip()!=rev:
    raise SystemExit("Expected BoardP4C6_VN at "+rev)
def original(name):
    return subprocess.check_output(["git","-C",str(sdk),"show","HEAD:esp32/"+name]).decode()
def section(s,a,b):
    return s[s.index(a):s.index(b,s.index(a))]
m=sdk/"components/muse"
base=here.parent/"orbe-tft/main"
d=m/"boards"
shutil.copy(here/"dual-tft.csv",sdk)
shutil.copy(here/"lilygo.defaults",sdk/"devices")
for name in ["hi8561_driver.h","hi8561_driver.cpp","tft.h","tft.cpp"]:
    shutil.copy(base/name,d)
p=d/"tft.cpp"
s=p.read_text().replace("static void xl_update",'''static i2c_master_bus_handle_t bus0;
static esp_lcd_panel_io_handle_t panel_io;
extern "C" i2c_master_bus_handle_t lily_bus(void) {return bus0;}
extern "C" esp_lcd_panel_io_handle_t lily_io(void) {return panel_io;}
static void xl_update''').replace("    i2c_master_dev_handle_t power;", "    bus0=i2c;\n    i2c_master_dev_handle_t power;").replace("    return panel;","    panel_io=io;\n    return panel;").replace(".num_fbs = 2",".num_fbs = 1")
p.write_text(s.replace(".pixel_format = LCD_COLOR_PIXEL_FORMAT_RGB565",".in_color_format = LCD_COLOR_FMT_RGB565"))
cm=original("components/muse/CMakeLists.txt")
cm=cm.replace(section(cm,"        # The panel and touch drivers","    endif()"),'        list(APPEND srcs "boards/lilygo.c" "boards/tft.cpp" "boards/hi8561_driver.cpp")\n')
(m/"CMakeLists.txt").write_text(cm)
s=original("components/muse/muse_settings.c")
s=s.replace(section(s,'        ESP_LOGW(TAG, "NVS layout changed','    }'),'        return err; /* DualMesh shares this partition. Never erase it. */\n')
(m/"muse_settings.c").write_text(s)
b=original("components/muse/boards/board_p4r_lcd43.c")
a=original("components/muse/boards/board_aipi.c")
head=b[:b.index(" */")+3]+'\n'+section(b,'#include "driver/gpio.h"','#include "p4r/')
disp=section(b,'static lv_display_t *display_start','    esp_lcd_panel_io_handle_t io =')+'''
    if(lvgl_port_init(&cfg)!=ESP_OK) return NULL;
    esp_lcd_panel_io_handle_t io=lily_io();
'''+section(b,'    const lvgl_port_display_cfg_t dc','    lv_display_set_rotation').replace('PANEL_H * STRIP_ROWS','PANEL_W * 24').replace('.sw_rotate = 1','.sw_rotate = 0')+'''
    if(touch_ready()){
        lv_indev_t *dev=lv_indev_create();
        if(dev){
            lv_indev_set_type(dev,LV_INDEV_TYPE_POINTER);
            lv_indev_set_display(dev,disp);
            lv_indev_set_read_cb(dev,touch_read);
            *touch=dev;
        }
    }
'''+section(b,'    lvgl_port_unlock();\n    return disp;', 'static void set_brightness')
audio=section(a,'static esp_err_t audio_init','static unsigned poll_buttons').replace('.port = I2C_NUM_0','.port = I2C_NUM_1').replace('.use_mclk = false','.use_mclk = true')
(d/"lilygo.c").write_text(head+(here/"lilygo.inc").read_text()+disp+audio+(here/"board.inc").read_text())
av=m/"avatar"
av.mkdir(exist_ok=True)
for f in (base/"orbe").glob("*.h"): shutil.copy(f,av)
s=(base/"main.c").read_text()
s=s[:s.index("void app_main")].replace('#include "tft.h"','').replace('#include "orbe_audio.h"','#include "muse_pixel.h"\n#include "esp_attr.h"').replace('static uint16_t grid','EXT_RAM_BSS_ATTR static uint16_t grid')
(av/"muse_pixel.c").write_text(s+(here/"avatar.inc").read_text())
