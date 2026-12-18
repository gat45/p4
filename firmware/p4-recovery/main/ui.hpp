// SPDX-License-Identifier: GPL-3.0
// Shared by the TFT target and the SDL desktop simulator.
#pragma once
lv_obj_t *scan_btn;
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
    lv_obj_set_height(btn,76);
    lv_obj_set_style_bg_color(btn,lv_color_hex(0x21303C),0);
    lv_obj_set_style_bg_color(btn,lv_color_hex(0x185650),LV_STATE_CHECKED);
    lv_obj_set_style_text_color(btn,lv_color_hex(0xF1F6FC),0);
    lv_obj_set_style_border_color(btn,lv_color_hex(0x354858),0);
    lv_obj_add_event_cb(
        btn,
        [](lv_event_t *e) {
          lv_obj_t *btn = (lv_obj_t *)lv_event_get_target(e);
          if (installing.load()) return;
          for(uint32_t i=0;i<lv_obj_get_child_count(g_file_list);i++)
            lv_obj_clear_state(lv_obj_get_child(g_file_list,i),LV_STATE_CHECKED);
          lv_obj_add_state(btn,LV_STATE_CHECKED);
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
  lv_obj_set_style_pad_all(scr, 24, 0);
  lv_obj_set_style_pad_row(scr, 18, 0);

  auto *eyebrow=lv_label_create(scr);
  lv_label_set_text(eyebrow,"LILYGO   /   T-DISPLAY P4 TFT");
  lv_obj_set_style_text_font(eyebrow,&lv_font_montserrat_16,0);
  lv_obj_set_style_text_color(eyebrow,lv_color_hex(0x65D9CC),0);
  lv_obj_t *title = lv_label_create(scr);
  lv_label_set_text(title, "Recovery   R2.11");
  lv_obj_set_style_text_font(title, &lv_font_montserrat_28, 0);
  lv_obj_set_style_text_color(title, lv_color_hex(0xE8EDF2), 0);


  app_label=lv_label_create(scr);
  lv_obj_set_style_text_align(app_label,LV_TEXT_ALIGN_CENTER,0);
  lv_obj_set_style_text_color(app_label,lv_color_hex(0xE8EDF2),0);
  boot_btn=Button(scr,"Verifier et demarrer",0x006963,LV_EVENT_CLICKED,[](lv_event_t *){
#ifdef ESP_PLATFORM
    RequestBoot();
#else
    if (!StartBoot() && !installing.load()) lv_label_set_text(g_progress_label,"Demarrage refuse");
#endif
  });
  scan_btn=Button(scr,"Ouvrir / relire la microSD",0x23599A,LV_EVENT_CLICKED,ScanCard);
  g_file_list = lv_list_create(scr);
#if defined(ESP_PLATFORM) || defined(P4_PREVIEW_LIVE)
  lv_obj_set_size(g_file_list, lv_pct(100), 298);
#else
  lv_obj_set_size(g_file_list, lv_pct(100), 392);
#endif
  lv_obj_set_style_border_color(g_file_list,lv_color_hex(0x354858),0);
  lv_obj_set_style_bg_color(g_file_list, lv_color_hex(0x1C242C), 0);

  g_selected_label = lv_label_create(scr);

  lv_obj_set_style_text_color(g_selected_label, lv_color_hex(0xC4CDD6), 0);


  lv_obj_set_width(g_selected_label,lv_pct(100));
  lv_label_set_long_mode(g_selected_label,LV_LABEL_LONG_DOT);
  lv_obj_set_height(g_selected_label,32);
  lv_obj_set_style_text_align(g_selected_label,LV_TEXT_ALIGN_CENTER,0);
  install_btn=Button(scr,"Maintenir pour installer / restaurer",0x904119,
                     LV_EVENT_LONG_PRESSED,[](lv_event_t *){StartInstall();});
#if defined(ESP_PLATFORM) || defined(P4_PREVIEW_LIVE)
  Button(scr,"Maintenir pour migrer les donnees Meck",0x315773,
         LV_EVENT_LONG_PRESSED,RequestMigration);
#endif
  g_progress_bar = lv_bar_create(scr);
  lv_obj_set_size(g_progress_bar, lv_pct(100), 18);
  lv_bar_set_range(g_progress_bar, 0, 100);
  lv_obj_add_flag(g_progress_bar, LV_OBJ_FLAG_HIDDEN);

  g_progress_label = lv_label_create(scr);
  lv_obj_set_width(g_progress_label,lv_pct(100));
  lv_obj_set_style_text_align(g_progress_label,LV_TEXT_ALIGN_CENTER,0);
  lv_label_set_text(g_progress_label,"");
  lv_obj_set_style_text_color(g_progress_label, lv_color_hex(0x8FD18C), 0);

  auto *foot=lv_label_create(scr);
#if defined(P4_LIVE_TABLE) || defined(P4_PREVIEW_LIVE)
  lv_label_set_text(foot,"1 emplacement   /   7,875 Mio");
#else
  lv_label_set_text(foot,"1 emplacement   /   13,5 Mio");
#endif
  lv_obj_set_style_text_color(foot,lv_color_hex(0x94A9BC),0);
  lv_obj_set_style_text_font(foot,&lv_font_montserrat_16,0);
  RefreshApp();
  RefreshFileList();
}
