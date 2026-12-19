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

#include "esp_rom_crc.h"
#include "esp_app_desc.h"
#include "esp_image_format.h"
#include "esp_app_format.h"
#include "esp_lcd_mipi_dsi.h"
#include "esp_ota_ops.h"
#include "esp_partition.h"
#include "nvs_flash.h"
#include "nvs.h"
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
#include "migration.hpp"

void MigrationTask(void *) {
  SetProgress("Sauvegarde et migration Meck...",-1);
  auto result=migration::run(true);
  SetProgress(migration::message(result),-1);
  installing.store(false);
  printf("Recovery worker=%s stack_free=%lu\n",pcTaskGetName(nullptr),(unsigned long)uxTaskGetStackHighWaterMark(nullptr));
  vTaskDelete(nullptr);
}
void RequestMigration(lv_event_t *) {
  if(installing.exchange(true)) return;
  if(xTaskCreate(MigrationTask,"migrate",24576,nullptr,3,nullptr)!=pdPASS) {
    lv_label_set_text(g_progress_label,"Memoire insuffisante");
    installing.store(false);
  }
}

void RefreshApp();
void RefreshFileList();
std::atomic<uint32_t> uiCycles{0};

// The caller owns installing until restart or an explicit refusal.
// The UART path also works without a display.
void BootLocked(bool screen) {
  const bool pending=migration::blocked();
  const auto before=uiCycles.load();
  const auto start=esp_timer_get_time();
  const bool granted=!pending && Boot();
  printf("Boot check ok=%d elapsed_us=%lld lvgl_cycles=%lu stack_free=%lu\n",
         int(granted),(long long)(esp_timer_get_time()-start),
         (unsigned long)(uiCycles.load()-before),
         (unsigned long)uxTaskGetStackHighWaterMark(nullptr));
  if (granted) esp_restart();
  puts(pending ? "MIG pending - boot refused" : "Boot refused by recovery");
  if (screen) SetProgress(pending ? "Reprendre sauvegarde ou migration Meck" : "Demarrage refuse",-1);
  installing.store(false);
}
void StartBoot() {
  if (!installing.exchange(true)) BootLocked(false);
}
void BootTask(void *) {
  BootLocked(true);
  printf("Recovery worker=%s stack_free=%lu\n",pcTaskGetName(nullptr),(unsigned long)uxTaskGetStackHighWaterMark(nullptr));
  vTaskDelete(nullptr);
}
void RequestBoot() {
  if (installing.exchange(true)) return;
  lv_obj_add_flag(g_progress_bar,LV_OBJ_FLAG_HIDDEN);
  lv_label_set_text(g_progress_label,"Verification du firmware...");
  if (xTaskCreate(BootTask,"boot-check",20480,nullptr,3,nullptr)!=pdPASS) {
    lv_label_set_text(g_progress_label,"Memoire insuffisante");
    installing.store(false);
  }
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
  printf("Recovery worker=%s stack_free=%lu\n",pcTaskGetName(nullptr),(unsigned long)uxTaskGetStackHighWaterMark(nullptr));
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

void CardTask(void *) {
  auto &driver=lilygo_device_driver::TDisplayP4Driver::GetInstance();
  bool mounted=Output(lilygo_device_driver::t_display_p4::gpio::xl9535::kSdPowerEn,0);
  if (mounted) {
    vTaskDelay(pdMS_TO_TICKS(50));
    mounted=driver.InitSdmmc("/sdcard");
  }
  auto result=mounted ? ResumePartial() : ResumeResult::None;
  const char *status=!mounted ? "Carte absente ou illisible" :
      result==ResumeResult::Saved ? "Sauvegarde reprise et verifiee" :
      result==ResumeResult::Blocked ? "Sauvegarde .tmp a controler" : "Carte montee";
  _lock_acquire(&g_lvgl_lock);
  g_sd_ok=mounted;
  RefreshFileList();
  lv_obj_add_flag(g_progress_bar,LV_OBJ_FLAG_HIDDEN);
  lv_label_set_text(g_progress_label,status);
  installing.store(false);
  _lock_release(&g_lvgl_lock);
  printf("Recovery worker=%s stack_free=%lu\n",pcTaskGetName(nullptr),(unsigned long)uxTaskGetStackHighWaterMark(nullptr));
  vTaskDelete(nullptr);
}

void ScanCard(lv_event_t *) {
  if (installing.exchange(true)) return;
  lv_label_set_text(g_progress_label,"Lecture microSD...");
  if (xTaskCreate(CardTask,"sd-resume",24576,nullptr,4,nullptr)!=pdPASS) {
    installing.store(false);
    lv_label_set_text(g_progress_label,"Memoire insuffisante");
  }
}

#include "ui.hpp"

/* ---------- display plumbing ---------- */

void LvglTask(void *arg) {
  for (;;) {
    _lock_acquire(&g_lvgl_lock);
    uint32_t next = lv_timer_handler();
    ++uiCycles;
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
        puts("P4 Recovery R2.12 | list | boot | nvs-backup | nvs-migrate");
        if (Inspect(app,meta,digest) && esp_ota_get_partition_description(app,&desc)==ESP_OK)
          printf("%.31s %.31s %lu bytes\n",desc.project_name,desc.version,(unsigned long)meta.image_len);
        else puts("No verified application");
        installing.store(false);
      } else if (!strcmp(line,"nvs-backup") || !strcmp(line,"nvs-migrate")) {
        if (installing.exchange(true)) { puts("Busy"); continue; }
        auto result=migration::run(!strcmp(line,"nvs-migrate"));
        printf("MIG result: %s\n",migration::message(result));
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
  puts("R2: recovery entered");
  if (!Active()) { printf("Layout mismatch - writes disabled\n"); return; }
  // Clear a stale selection only if the bootloader actually selected an OTA image.
  const auto *target=esp_ota_get_boot_partition();
  if (!target || (target->subtype!=ESP_PARTITION_SUBTYPE_APP_FACTORY &&
      esp_ota_set_boot_partition(esp_ota_get_running_partition())!=ESP_OK)) { puts("Recovery OTA selection failed"); return; }
  if (xTaskCreate(SerialTask,"serial",24576,nullptr,3,nullptr)!=pdPASS) puts("UART task unavailable");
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
  if (!display) { puts("LVGL display unavailable"); return; }
  lv_display_set_color_format(display, LV_COLOR_FORMAT_RGB565);

  size_t buf_size = (size_t)info.width * info.height * sizeof(uint16_t);
  void *buf = heap_caps_aligned_alloc(128, buf_size, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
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
    if (!indev) { puts("LVGL touch allocation failed - serial only"); return; }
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
      driver.bus().screen_mipi_bus->device_handle(), &cbs, display)!=ESP_OK) { puts("DPI callback registration failed"); return; }

  _lock_acquire(&g_lvgl_lock);
  BuildUi(display);
  _lock_release(&g_lvgl_lock);

  if (is_tft) {
    driver.chip().hi8561_backlight->StartGradientTime(100, 500);
  }
  if (xTaskCreate(LvglTask,"lvgl",12288,nullptr,5,nullptr)!=pdPASS) { puts("LVGL task unavailable"); return; }
}
