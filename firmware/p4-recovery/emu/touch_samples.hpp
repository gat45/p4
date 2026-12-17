// ESP-EMU-only HI8561 samples. Included after ui.hpp by panel_mock.py.
// The real driver decodes the five returned bytes and LVGL dispatches events.
extern "C" bool emu_sample(uint8_t *sample) {
  memset(sample,0xff,5);
  static int stage=0;
  static uint32_t start=0, next=0;
  static int x=0,y=0;
  uint32_t now=lv_tick_get();
  if (start && now-start >= (stage==3 ? 800u : 110u)) {
    start=0; stage++; next=now+250;
    return true;
  }
  if (!start) {
    if (now<next || installing.load() || !scan_btn) return true;
    lv_obj_t *target=nullptr;
    switch(stage) {
    case 0:
      target=scan_btn;
      break;
    case 1:
      if (!g_sd_ok || strcmp(lv_label_get_text(g_progress_label),"Sauvegarde reprise et verifiee")) {
        printf("TOUCH fail scan: %s\n",lv_label_get_text(g_progress_label));
        stage=99; return true;
      }
      puts("TOUCH SD mounted and backup resumed");
      for(uint32_t i=0;i<lv_obj_get_child_count(g_file_list);++i) {
        auto *row=lv_obj_get_child(g_file_list,i);
        if (!strcmp(lv_list_get_button_text(g_file_list,row),"new.bin")) target=row;
      }
      break;
    case 2:
      if (g_selected_file!="/sdcard/P4/firmware/new.bin") {
        puts("TOUCH fail selection"); stage=99; return true;
      }
      puts("TOUCH selected new.bin");
      target=install_btn;
      break;
    case 3:
      if (g_selected_file.empty() || lv_obj_has_state(install_btn,LV_STATE_DISABLED)) {
        puts("TOUCH fail short tap"); stage=99; return true;
      }
      puts("TOUCH short tap ignored");
      target=install_btn;
      break;
    case 4:
      printf("TOUCH install result %s\n",lv_label_get_text(g_progress_label));
      if (strcmp(lv_label_get_text(g_progress_label),"Image verifiee. Demarrage manuel.")) {
        stage=99; return true;
      }
      target=boot_btn;
      break;
    default: return true;
    }
    if (!target) { puts("TOUCH fail target"); stage=99; return true; }
    lv_area_t a;
    lv_obj_get_coords(target,&a);
    if (a.x2-a.x1<100 || a.y2-a.y1<10) return true;
    x=(a.x1+a.x2)/2; y=(a.y1+a.y2)/2;
    if (x<=0 || y<=0) return true;
    printf("TOUCH stage=%d x=%d y=%d\n",stage,x,y);
    start=now;
  }
  sample[0]=x>>8; sample[1]=x; sample[2]=y>>8; sample[3]=y; sample[4]=100;
  return true;
}
