
static unsigned poll_buttons(void) {
    static bool held;
    bool down=!gpio_get_level(GPIO_NUM_35);
    if(held==down) return 0;
    held=down;
    return down?MUSE_BTN_TALK_PRESS:MUSE_BTN_TALK_RELEASE;
}
static void set_brightness(int pct) {
    unsigned level=pct<=0?0:pct>=100?255:pct*255/100;
    ledc_set_duty(LEDC_LOW_SPEED_MODE,LEDC_CHANNEL_0,level);
    ledc_update_duty(LEDC_LOW_SPEED_MODE,LEDC_CHANNEL_0);
}
static const muse_board_t board={
    .name="LilyGO P4 Orbe TFT",.width=PANEL_W,.height=PANEL_H,.round=false,
    .touch=true,.touch_talk=true,.talk_button="BOOT",.talk_hint={LV_ALIGN_BOTTOM_MID,0,-12},
    .frame_ms=40,.init=init,.display_start=display_start,.display_lock=display_lock,
    .display_unlock=display_unlock,.set_brightness=set_brightness,.audio_init=audio_init,
    .mic_slot=0,.poll_buttons=poll_buttons
};
const muse_board_t *muse_board_get(void) {return &board;}
