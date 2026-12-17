// ESP-EMU only, inserted after ui.hpp by panel_mock.py. No LVGL event injection.
extern "C" bool emu_sample(uint8_t *sample) {
  memset(sample,0xff,5);
  static unsigned stage=0;
  static bool pressed=false;
  static uint32_t start=0;
  static int x=0,y=0;
  uint32_t now=lv_tick_get();
  if (stage==2 && !installing.load() && now-start>=300) {
    printf("TOUCH final %s\n",lv_label_get_text(g_progress_label));
    stage=3;
  }
  if (stage>1) return true;
  if (pressed && now-start >= (stage==0 ? 110u : 850u)) {
    printf("TOUCH release stage=%u duration=%lu\n",stage,(unsigned long)(now-start));
    pressed=false;
    ++stage;
    start=now;
    return true;
  }
  if (!pressed) {
    if (now-start<300 || installing.load() || !g_progress_label) return true;
    const char *status=lv_label_get_text(g_progress_label);
    if (stage==1) {
      if (*status) { puts("TOUCH fail short tap changed status"); stage=9; return true; }
      puts("TOUCH migration short ignored");
    }
    lv_obj_t *screen=lv_screen_active(), *button=nullptr;
    for(uint32_t i=0;i<lv_obj_get_child_count(screen);i++) {
      auto *child=lv_obj_get_child(screen,i);
      if (!lv_obj_check_type(child,&lv_button_class)) continue;
      auto *label=lv_obj_get_child(child,0);
      if (label && lv_obj_check_type(label,&lv_label_class) &&
          !strcmp(lv_label_get_text(label),"Maintenir pour migrer les donnees Meck"))
        button=child;
    }
    if (!button) { puts("TOUCH fail missing button"); stage=9; return true; }
    lv_area_t a, s;
    lv_obj_get_coords(button,&a);
    lv_obj_get_coords(screen,&s);
    if (a.x2-a.x1<100 || a.y2-a.y1<10) return true;
    if (a.x1<s.x1 || a.x2>s.x2 || a.y1<s.y1 || a.y2>s.y2 ||
        !lv_obj_is_visible(button) || lv_obj_has_state(button,LV_STATE_DISABLED)) {
      puts("TOUCH fail migration inaccessible"); stage=9; return true;
    }
    x=(a.x1+a.x2)/2; y=(a.y1+a.y2)/2;
    printf("TOUCH migration stage=%u x=%d y=%d\n",stage,x,y);
    pressed=true;
    start=now;
  }
  sample[0]=x>>8; sample[1]=x; sample[2]=y>>8; sample[3]=y; sample[4]=100;
  return true;
}
