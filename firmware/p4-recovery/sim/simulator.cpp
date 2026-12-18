// SPDX-License-Identifier: GPL-3.0
#include <dirent.h>
#include <atomic>
#include <SDL2/SDL.h>
#include "lvgl.h"
using esp_err_t=int;
constexpr int ESP_FAIL=-1;
#include "../tests/flash_mock.hpp"

constexpr char kFirmwareDir[]="microSD/P4/firmware";
bool g_sd_ok=false;
std::atomic<bool> installing{false};
lv_obj_t *app_label,*boot_btn,*install_btn,*g_file_list,*g_selected_label;
lv_obj_t *g_progress_bar,*g_progress_label;
std::string g_selected_file;
lv_display_t *screen;

void SetProgress(const char *text,int pct) {
  lv_label_set_text(g_progress_label,text);
  if(pct<0) lv_obj_add_flag(g_progress_bar,LV_OBJ_FLAG_HIDDEN);
  else {
    lv_obj_clear_flag(g_progress_bar,LV_OBJ_FLAG_HIDDEN);
    lv_bar_set_value(g_progress_bar,pct,LV_ANIM_OFF);
  }
  lv_refr_now(screen);
}
#include "../main/storage.hpp"
int esp_ota_get_partition_description(const esp_partition_t *p,esp_app_desc_t *d){
  if(esp_partition_read(p,32,d,sizeof(*d))!=ESP_OK) return -1;
  return d->magic_word==ESP_APP_DESC_MAGIC_WORD ? ESP_OK:-1;
}

void RefreshApp();
void RefreshFileList();
void ScanCard(lv_event_t *) {
  g_sd_ok=fs::is_directory(kFirmwareDir);
  RefreshFileList();
  SetProgress(g_sd_ok?"Carte virtuelle montee":"Dossier microSD absent",-1);
}
bool StartBoot(){
  if(!Boot()) return false;
  SetProgress("Demarrage simule - aucune execution",-1);
  return true;
}
void StartInstall(){
  if(g_selected_file.empty() || !g_sd_ok || installing.exchange(true)) return;
  FILE *f=fopen(g_selected_file.c_str(),"rb");
  struct stat st{};
  if(f && !stat(g_selected_file.c_str(),&st) && st.st_size>0)
    Install(f,st.st_size);
  else SetProgress("Image inaccessible",-1);
  if(f) fclose(f);
  RefreshApp();
  RefreshFileList();
  installing.store(false);
}
#ifdef P4_PREVIEW_LIVE
void RequestMigration(lv_event_t *) { SetProgress("Migration non simulee",-1); }
#endif
#include "../main/ui.hpp"

void pump(unsigned ms){
  auto begin=SDL_GetTicks();
  do {lv_timer_handler();SDL_Delay(4);} while(SDL_GetTicks()-begin<ms);
}
void click(lv_obj_t *obj,unsigned hold=100) {
  assert(obj);
  lv_obj_scroll_to_view(obj,LV_ANIM_OFF);
  pump(100);
  lv_area_t a;
  lv_obj_get_coords(obj,&a);
  SDL_Event ev{};
  ev.button.windowID=1;
  ev.button.button=SDL_BUTTON_LEFT;
  ev.button.x=(a.x1+a.x2)/2;
  ev.button.y=(a.y1+a.y2)/2;
  ev.type=SDL_MOUSEBUTTONDOWN;
  assert(SDL_PushEvent(&ev)==1);
  pump(hold);
  ev.type=SDL_MOUSEBUTTONUP;
  assert(SDL_PushEvent(&ev)==1);
  pump(180);
}
lv_obj_t *find_file(const char *name){
  for(uint32_t i=0;i<lv_obj_get_child_count(g_file_list);i++){
    auto *item=lv_obj_get_child(g_file_list,i);
    if(!lv_obj_check_type(item,&lv_list_button_class)) continue;
    if(strstr(lv_list_get_button_text(g_file_list,item),name))return item;
  }
  return nullptr;
}
void capture(){
  auto *draw=lv_snapshot_take(lv_screen_active(),LV_COLOR_FORMAT_RGB565);
  assert(draw && draw->header.w==540 && draw->header.h==1168);
  auto *surface=SDL_CreateRGBSurfaceFrom(draw->data,540,1168,16,draw->header.stride,
                                        0xf800,0x07e0,0x001f,0);
  assert(surface && SDL_SaveBMP(surface,"preview.bmp")==0);
  SDL_FreeSurface(surface);
  lv_draw_buf_destroy(draw);
}
int main(int argc,char **argv){
  bool test=argc==2 && !strcmp(argv[1],"--test");
  if(test) SDL_setenv("SDL_VIDEODRIVER","dummy",1);
  SDL_SetMainReady();
  lv_init();
  screen=lv_sdl_window_create(540,1168);
  assert(screen);
  lv_sdl_window_set_title(screen,"P4 Recovery R2.10 - Simulation PC / RAM");
  lv_sdl_window_set_resizeable(screen,false);
  SDL_Rect area{};
  if(!test && SDL_GetDisplayUsableBounds(0,&area)==0 && area.h<1220)
    lv_sdl_window_set_zoom(screen,area.h<930?0.5f:0.75f);
  lv_sdl_mouse_create();
  BuildUi(screen);
  pump(200);
  if(!test) for(;;)pump(16);
  assert(lv_obj_has_state(boot_btn,LV_STATE_DISABLED) && !g_sd_ok);
  click(scan_btn);
  assert(g_sd_ok);
  click(find_file("Meck-092-WiFi.bin"));
  assert(!g_selected_file.empty());
  click(install_btn);
  assert(erases==0);
  click(install_btn,950);
  assert(erases==1 && !lv_obj_has_state(boot_btn,LV_STATE_DISABLED));
  capture();
  click(boot_btn);
  assert(boots==1);
#ifdef P4_PREVIEW_LIVE
  puts("PASS simulated mount, select, short press blocked, install and one-shot request");
  return 0;
#endif
  click(find_file("JARVIX-demo.bin"));
  click(install_btn,950);
  assert(erases==2);
  click(find_file("save-"));
  click(install_btn,950);
  assert(erases==3);
  assert(strstr(lv_label_get_text(app_label),"0.9.2-tft-at"));
  puts("PASS SDL pointer events: mount, select, short press blocked, install, simulated boot, replace, restore");
  return 0;
}
