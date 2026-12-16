"""Run from the Meck-P4 root with Python 3 and a host C compiler."""
from pathlib import Path
import subprocess
import tempfile

test = Path(__file__).resolve().parent
src = test.parents[1] / "components/meshcore"
ui = (src / "MeckUI.cpp").read_text(encoding="utf-8")
start = ui.index('#if CONFIG_MECK_LORAFISH', ui.index('#include "OrbePage.h"'))
defines = ui[start:ui.index("static lv_obj_t *g_home_tiles", start)]
def function(signature):
    start = ui.index(signature + " {")
    return ui[start:ui.index("\n}", start)+2]

navigation = """
#include <stdint.h>
#include <assert.h>
#include "sdkconfig.h"
""" + defines + """
typedef int lv_event_t;
typedef int lv_dir_t;
enum {LV_EVENT_GESTURE, LV_DIR_RIGHT, LV_DIR_LEFT, LV_ANIM_ON, LV_ANIM_OFF};
static int g_tileview=1, g_home_tiles[MECK_HOME_PAGE_COUNT], idx0, gesture;
static int meck_home_page_index(void) {return idx0;}
static int lv_event_get_code(int *e) {return *e;}
static int lv_indev_active(void) {return 1;}
static int lv_indev_get_gesture_dir(int dev) {return gesture;}
static void lv_tileview_set_tile_by_index(int v,unsigned x,int y,int anim) {
    assert(v==1 && x<MECK_HOME_PAGE_COUNT && y==0); idx0=x;
}
""" + function("static void on_home_wrap_gesture(lv_event_t *e)") + "\n" + function("static void meck_home_page_step(int delta)") + """
int main(void) {
    assert(MECK_ORBE_PAGE==MECK_HOME_PAGE_COUNT-1);
    assert(MECK_HIBERNATE_PAGE==7+CONFIG_MECK_LORAFISH);
    for(int i=0;i<MECK_HOME_PAGE_COUNT;i++) g_home_tiles[i]=1;
    meck_home_page_step(-1); assert(idx0==MECK_ORBE_PAGE);
    meck_home_page_step(-1); assert(idx0==MECK_HIBERNATE_PAGE);
    meck_home_page_step(1); assert(idx0==MECK_ORBE_PAGE);
    meck_home_page_step(1); assert(idx0==0);
    int event=LV_EVENT_GESTURE;
    gesture=LV_DIR_RIGHT; on_home_wrap_gesture(&event); assert(idx0==MECK_ORBE_PAGE);
    gesture=LV_DIR_LEFT; on_home_wrap_gesture(&event); assert(idx0==0);
}
"""
with tempfile.TemporaryDirectory() as tmp:
    nav = Path(tmp)/"navigation.c"
    nav.write_text(navigation, encoding="utf-8")
    exe = Path(tmp)/"check.exe"
    for file, fish in [(test/"test.c",0),(nav,0),(nav,1)]:
        subprocess.run(["gcc","-O2","-std=c11","-I",str(test),"-I",str(src),
                        f"-DCONFIG_MECK_LORAFISH={fish}",str(file),"-o",str(exe),"-lm"],check=True)
        subprocess.run([str(exe)],check=True)
print("TFT keyboard and gesture wrap OK (standard and LoRaFish)")
