// SPDX-License-Identifier: GPL-3.0
// P4 Recovery R1, adapted from pelgraine/DualMesh on 2026-12-17.
#include <unistd.h>
#include <dirent.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>

#include <string>
#include <atomic>
#include <algorithm>
#include "mbedtls/sha256.h"
#include <vector>
#include <memory>
#include <new>

#include "esp_app_desc.h"
#include "esp_image_format.h"
#include "esp_app_format.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lilygo_device_driver_library.h"
#include "lvgl.h"

namespace {


constexpr const char *kFirmwareDir = "/sdcard/P4/firmware";
_lock_t g_lvgl_lock;
bool g_sd_ok = false;
std::atomic<bool> installing{false};
lv_obj_t *app_label, *boot_btn, *install_btn, *g_file_list, *g_selected_label;
lv_obj_t *g_progress_bar, *g_progress_label;
std::string g_selected_file;

void SetProgress(const char *text, int pct) {
  _lock_acquire(&g_lvgl_lock);
  lv_label_set_text(g_progress_label, text);
  if (pct >= 0) {
    lv_bar_set_value(g_progress_bar, pct, LV_ANIM_OFF);
    lv_obj_clear_flag(g_progress_bar, LV_OBJ_FLAG_HIDDEN);
  } else {
    lv_obj_add_flag(g_progress_bar, LV_OBJ_FLAG_HIDDEN);
  }
  _lock_release(&g_lvgl_lock);
}


#include "storage.hpp"

void RefreshApp() {
  const auto *part=Active();
  esp_app_desc_t desc{};
  if (part && esp_ota_get_partition_description(part,&desc)==ESP_OK) {
    lv_label_set_text_fmt(app_label,"Application\n%.31s  %.31s",desc.project_name,desc.version);
    lv_obj_clear_state(boot_btn,LV_STATE_DISABLED);
  } else {
    lv_label_set_text(app_label,"Aucune application reconnue");
    lv_obj_add_state(boot_btn,LV_STATE_DISABLED);
  }
}

void StartBoot() {
  if (installing.exchange(true)) return;
  if (Boot()) esp_restart();
  printf("Boot refused by recovery\n");
  installing.store(false);
}
void RefreshFileList() {
  g_selected_file.clear();
  lv_label_set_text(g_selected_label,"Choisir une image .bin");
  lv_obj_clean(g_file_list);
  if (!g_sd_ok) {
    lv_list_add_text(g_file_list, "Ouvrir la microSD pour voir les images");
    return;
  }
  DIR *dir = opendir(kFirmwareDir);
  if (dir == NULL) {
    lv_list_add_text(g_file_list, "Dossier /P4/firmware absent");
    return;
  }
  int count = 0;
  struct dirent *ent;
  // Show the two known restore names before the bounded file list.
  std::vector<std::string> files;
  while ((ent = readdir(dir)) != NULL) {
    const char *dot = strrchr(ent->d_name, '.');
    if (dot == NULL || strcasecmp(dot, ".bin") != 0) continue;
    std::string name=ent->d_name;
    if (name.find_first_of("/\\\\:")!=std::string::npos) continue;
    if (files.size()<64) files.push_back(name);
    ++count;
  }
  closedir(dir);
  for (const auto &known:catalog) {
    std::string name=std::string("save-")+known.hex+".bin";
    struct stat st{};
    if (stat((std::string(kFirmwareDir)+"/"+name).c_str(),&st)) continue;
    files.erase(std::remove(files.begin(),files.end(),name),files.end());
    files.insert(files.begin(),name);
  }
  for (auto &name:files) {
    lv_obj_t *btn = lv_list_add_button(g_file_list, LV_SYMBOL_FILE, name.c_str());
    lv_obj_add_event_cb(
        btn,
        [](lv_event_t *e) {
          lv_obj_t *btn = (lv_obj_t *)lv_event_get_target(e);
          if (installing.load()) return;
          g_selected_file = std::string(kFirmwareDir) + "/" +
                            lv_list_get_button_text(g_file_list, btn);
          lv_label_set_text_fmt(g_selected_label, "Choix : %s",
                                lv_list_get_button_text(g_file_list, btn));
        },
        LV_EVENT_CLICKED, NULL);
  }
  if (count>64) lv_list_add_text(g_file_list,"Liste limitee a 64 images + sauvegardes");
  if (count == 0) lv_list_add_text(g_file_list, "Aucune image dans /P4/firmware");
}


void InstallTask(void *arg) {
  auto *path=static_cast<std::string *>(arg);
  FILE *f=fopen(path->c_str(),"rb");
  struct stat st{};
  if (f && !stat(path->c_str(),&st) && st.st_size>0) {
    SetProgress("Verification de l'image...",0);
    Install(f,st.st_size);
  } else SetProgress("Image inaccessible",-1);
  if (f) fclose(f);
  delete path;
  _lock_acquire(&g_lvgl_lock);
  RefreshApp();
  RefreshFileList();
  lv_obj_clear_state(install_btn, LV_STATE_DISABLED);
  installing.store(false);
  _lock_release(&g_lvgl_lock);
  vTaskDelete(nullptr);
}

void StartInstall() {
  if (g_selected_file.empty() || !g_sd_ok || installing.exchange(true)) return;
  auto *path=new(std::nothrow) std::string(g_selected_file);
  lv_obj_add_state(install_btn,LV_STATE_DISABLED);
  if (!path || xTaskCreate(InstallTask,"install",20480,path,4,nullptr)!=pdPASS) {
    delete path;
    installing.store(false);
    lv_obj_clear_state(install_btn,LV_STATE_DISABLED);
    lv_label_set_text(g_progress_label,"Memoire insuffisante");
  }
}

bool Output(cpp_bus_driver::Xl95x5::Pin pin, uint8_t level) {
  auto &io=lilygo_device_driver::TDisplayP4Driver::GetInstance().chip().xl9535;
  return io->GpioWrite(pin,level) &&
         io->SetGpioMode(pin,cpp_bus_driver::Xl95x5::Mode::kOutput);
}

// Deliberately skip the board-wide GPIO reset sequence.
bool PreparePanel() {
  using namespace lilygo_device_driver::t_display_p4::gpio::xl9535;
  if (!Output(kPowerEn3v3,0) || !Output(kPowerEn5v0,0)) return false;
  for (int level : {1,0,1}) {
    if (!Output(kScreenRst,level) || !Output(kTouchRst,level)) return false;
    vTaskDelay(pdMS_TO_TICKS(20));
  }
  return true;
}

void ScanCard(lv_event_t *) {
  if (installing.exchange(true)) return;
  auto &driver=lilygo_device_driver::TDisplayP4Driver::GetInstance();
  if (Output(lilygo_device_driver::t_display_p4::gpio::xl9535::kSdPowerEn,0)) {
    vTaskDelay(pdMS_TO_TICKS(50));
    g_sd_ok=driver.InitSdmmc("/sdcard");
  } else g_sd_ok=false;
  RefreshFileList();
  lv_label_set_text(g_progress_label,g_sd_ok ? "Carte montee" : "Carte absente ou illisible");
  installing.store(false);
}

lv_obj_t *Button(lv_obj_t *parent,const char *label, uint32_t color,
                 lv_event_code_t event, lv_event_cb_t action) {
  auto *btn=lv_button_create(parent);
  lv_obj_set_size(btn,lv_pct(100),76);
  lv_obj_set_style_bg_color(btn,lv_color_hex(color),0);
  auto *text=lv_label_create(btn);
  lv_label_set_text(text,label);
  lv_obj_center(text);
  lv_obj_add_event_cb(btn,action,event,nullptr);
  return btn;
}
void BuildUi(lv_display_t *display) {
  lv_obj_t *scr = lv_display_get_screen_active(display);
  lv_obj_set_style_bg_color(scr, lv_color_hex(0x101418), 0);
  lv_obj_set_flex_flow(scr, LV_FLEX_FLOW_COLUMN);
  lv_obj_set_flex_align(scr, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER,
                        LV_FLEX_ALIGN_CENTER);
  lv_obj_set_style_pad_all(scr, 16, 0);
  lv_obj_set_style_pad_row(scr, 14, 0);

  lv_obj_t *title = lv_label_create(scr);
  lv_label_set_text(title, "P4    /    RECOVERY    R1.1");
  lv_obj_set_style_text_font(title, &lv_font_montserrat_28, 0);
  lv_obj_set_style_text_color(title, lv_color_hex(0xE8EDF2), 0);


  app_label=lv_label_create(scr);
  lv_obj_set_style_text_color(app_label,lv_color_hex(0xE8EDF2),0);
  boot_btn=Button(scr,"Verifier et demarrer",0x006963,LV_EVENT_CLICKED,[](lv_event_t *){
    StartBoot();
    if (!installing.load()) lv_label_set_text(g_progress_label,"Demarrage refuse");
  });
  Button(scr,"Ouvrir / relire la microSD",0x23599A,LV_EVENT_CLICKED,ScanCard);
  g_file_list = lv_list_create(scr);
  lv_obj_set_size(g_file_list, lv_pct(100), 340);
  lv_obj_set_style_bg_color(g_file_list, lv_color_hex(0x1C242C), 0);

  g_selected_label = lv_label_create(scr);
  lv_label_set_text(g_selected_label, "Selected: (none)");
  lv_obj_set_style_text_color(g_selected_label, lv_color_hex(0xC4CDD6), 0);


  lv_obj_set_width(g_selected_label,lv_pct(100));
  install_btn=Button(scr,"Maintenir pour installer / restaurer",0x904119,
                     LV_EVENT_LONG_PRESSED,[](lv_event_t *){StartInstall();});
  g_progress_bar = lv_bar_create(scr);
  lv_obj_set_size(g_progress_bar, lv_pct(100), 18);
  lv_bar_set_range(g_progress_bar, 0, 100);
  lv_obj_add_flag(g_progress_bar, LV_OBJ_FLAG_HIDDEN);

  g_progress_label = lv_label_create(scr);
  lv_label_set_text(g_progress_label, "");
  lv_obj_set_style_text_color(g_progress_label, lv_color_hex(0x8FD18C), 0);

  RefreshApp();
  RefreshFileList();
}

/* ---------- display plumbing ---------- */

void LvglTask(void *arg) {
  for (;;) {
    _lock_acquire(&g_lvgl_lock);
    uint32_t next = lv_timer_handler();
    _lock_release(&g_lvgl_lock);
    if (next < 10) next = 10;
    if (next > 40) next = 40;
    vTaskDelay(pdMS_TO_TICKS(next));
  }
}

void SerialTask(void *arg) {
  char line[64];
  size_t pos = 0;
  for (;;) {
    int c = getchar();
    if (c == EOF) {
      clearerr(stdin);
      vTaskDelay(pdMS_TO_TICKS(50));
      continue;
    }
    if (c == '\r' || c == '\n') {
      if (pos == 0) continue;
      line[pos] = '\0';
      pos = 0;
      if (strcmp(line, "list") == 0 || strcmp(line, "help") == 0) {
        if (installing.exchange(true)) { puts("Busy"); continue; }
        esp_image_metadata_t meta{};
        uint8_t digest[32];
        const auto *app=Active();
        esp_app_desc_t desc{};
        puts("P4 Recovery R1 | list | boot");
        if (Inspect(app,meta,digest) && esp_ota_get_partition_description(app,&desc)==ESP_OK)
          printf("%.31s %.31s %lu bytes\n",desc.project_name,desc.version,(unsigned long)meta.image_len);
        else puts("No verified application");
        installing.store(false);
      } else if (strcmp(line, "boot") == 0) {
        StartBoot();
      } else {
        printf("unknown command: '%s'\n", line);
      }
    } else if (pos < sizeof(line) - 1) {
      line[pos++] = (char)c;
    }
  }
}

}  // namespace


extern "C" void app_main(void) {
  if (!Active()) { printf("Layout mismatch - writes disabled\n"); return; }
  // Clear a stale selection only if the bootloader actually selected an OTA image.
  const auto *target=esp_ota_get_boot_partition();
  if (!target || (target->subtype!=ESP_PARTITION_SUBTYPE_APP_FACTORY &&
      esp_ota_set_boot_partition(esp_ota_get_running_partition())!=ESP_OK)) return;
  xTaskCreate(SerialTask,"serial",8192,nullptr,3,nullptr);
  auto &driver=lilygo_device_driver::TDisplayP4Driver::GetInstance();
  driver.CreateDrivers();
  if (!driver.InitPower() || !driver.InitXl9535() || !PreparePanel() ||
      !driver.InitSgm38121() || !driver.InitScreen() ||
      driver.screen_type()!=lilygo_device_driver::t_display_p4::device::ScreenType::kHi8561) {
    printf("TFT unavailable - serial only\n");
    return;
  }
  bool touch_ok=driver.InitTouch();
  driver.InitScreenBacklight();
  const auto &info = driver.screen_info();
  const bool is_tft = driver.screen_type() ==
                      lilygo_device_driver::t_display_p4::device::ScreenType::kHi8561;

  lv_init();
  lv_tick_set_cb([]() -> uint32_t { return (uint32_t)(esp_timer_get_time() / 1000); });

  lv_display_t *display = lv_display_create(info.width, info.height);
  if (!display) return;
  lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);

  size_t buf_size = (size_t)info.width * info.height * sizeof(uint16_t);
  void *buf = heap_caps_malloc(buf_size, MALLOC_CAP_SPIRAM);
  if (!buf) { puts("Display memory unavailable"); return; }
  lv_display_set_buffers(display, buf, NULL, buf_size, LV_DISPLAY_RENDER_MODE_PARTIAL);

  if (is_tft) {
    lv_display_set_user_data(display, driver.chip().hi8561.get());
    lv_display_set_flush_cb(display, [](lv_display_t *disp, const lv_area_t *area,
                                        uint8_t *px_map) {
      auto *screen = (cpp_bus_driver::Hi8561 *)lv_display_get_user_data(disp);
      screen->SendColorStreamCoordinate(area->x1, area->y1, area->x2 + 1, area->y2 + 1,
                                        px_map);
    });
  }
  if (touch_ok) {
    lv_indev_t *indev = lv_indev_create();
    lv_indev_set_type(indev, LV_INDEV_TYPE_POINTER);
    lv_indev_set_user_data(indev, (void *)(intptr_t)is_tft);
    lv_indev_set_read_cb(indev, [](lv_indev_t *indev, lv_indev_data_t *data) {
      auto &drv = lilygo_device_driver::TDisplayP4Driver::GetInstance();
      bool tft = (bool)(intptr_t)lv_indev_get_user_data(indev);
      data->state = LV_INDEV_STATE_REL;
      if (tft) {
        cpp_bus_driver::Hi8561Touch::TouchPoint tp;
        if (drv.chip().hi8561_touch->GetSingleTouchPoint(tp)) {
          data->state = LV_INDEV_STATE_PR;
          data->point.x = tp.info[0].x;
          data->point.y = tp.info[0].y;
        }
      }
    });
  }

  esp_lcd_dpi_panel_event_callbacks_t cbs = {
      .on_color_trans_done =
          [](esp_lcd_panel_handle_t, esp_lcd_dpi_panel_event_data_t *,
             void *user_ctx) -> bool {
        lv_display_flush_ready((lv_display_t *)user_ctx);
        return false;
      },
      .on_frame_buf_complete = NULL,
      .on_vsync = NULL,
  };
  if (esp_lcd_dpi_panel_register_event_callbacks(
      driver.bus().screen_mipi_bus->device_handle(), &cbs, display)!=ESP_OK) return;

  _lock_acquire(&g_lvgl_lock);
  BuildUi(display);
  _lock_release(&g_lvgl_lock);

  if (is_tft) {
    driver.chip().hi8561_backlight->StartGradientTime(100, 500);
  }
  xTaskCreate(LvglTask,"lvgl",12288,nullptr,5,nullptr);
}
