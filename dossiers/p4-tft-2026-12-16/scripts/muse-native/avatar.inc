static int side=192;
static nvs_handle_t store;
static int64_t last_step, last_frame, next_save;
static float rotation;
static unsigned cost;
static bool started, persist;
uint32_t muse_pixel_accent(muse_mode_t mode) {
    switch(mode) {
        case MUSE_MODE_LISTENING: return 0x00eeff;
        case MUSE_MODE_THINKING: return 0xb47cff;
        case MUSE_MODE_SPEAKING: return 0xffaa44;
        case MUSE_MODE_ERROR: return 0xff4455;
        default: return 0x48ceff;
    }
}
void muse_pixel_set_size(int px) {if(px>0) side=px;}
void muse_pixel_render(const muse_pose_t *pose) {
    int64_t now=esp_timer_get_time();
    if(!started){
        started=true;
        persist=nvs_open("orbe_p4",NVS_READWRITE,&store)==ESP_OK;
        if(persist) restore(store);
        next_save=now+900000000;
        last_frame=now;
    }
    if(!last_step || now-last_step>=95000){
        last_step=now;
        const unsigned ram=MALLOC_CAP_INTERNAL|MALLOC_CAP_8BIT;
        const unsigned ps=MALLOC_CAP_SPIRAM|MALLOC_CAP_8BIT;
        static const uint8_t phases[MUSE_MODE_COUNT]={
            [MUSE_MODE_BOOT]=WM_BOOT,[MUSE_MODE_IDLE]=WM_IDLE,[MUSE_MODE_LISTENING]=WM_LISTEN,
            [MUSE_MODE_THINKING]=WM_THINK,[MUSE_MODE_SPEAKING]=WM_SPEAK,
            [MUSE_MODE_ERROR]=WM_ERROR,[MUSE_MODE_OFF]=WM_OFF};
        WorldSample sample={.ms=(uint32_t)(now/1000),
            .phase=(unsigned)pose->mode<MUSE_MODE_COUNT?phases[pose->mode]:WM_IDLE,
            .value={heap_caps_get_free_size(ram),heap_caps_get_largest_free_block(MALLOC_CAP_DMA),
                heap_caps_get_free_size(ps),heap_caps_get_largest_free_block(ps),cost}};
        WorldPrediction prediction=world_step(&world,&sample);
        float input[]={isfinite(pose->level)?orb_clip(pose->level):0,
            isfinite(pose->happy)?orb_clip(pose->happy):0,
            pose->mode==MUSE_MODE_THINKING?1:orb_clip(prediction.expected[WM_COMPUTE]/100000.f),
            (float)sample.phase/WM_OFF};
        orb_step(&brain,input);
        snapshot();
        if(persist && now>=next_save && sample.phase==WM_IDLE && !world_defer(sample.phase,&prediction)){
            save(store);
            next_save=now+900000000;
        }
    }
    rotation=remainderf(rotation+.7f*flow.turn*fminf(1.f,(now-last_frame)/100000.f),6.2831853f);
    last_frame=now;
    memset(grid,0,sizeof grid);
    scene(rotation);
    if(flow.burst>.08f){
        float radius=19+26*(1-flow.burst);
        for(int i=0;i<192;i++){
            float a=i*6.2831853f/192;
            shine(96+radius*cosf(a),94+radius*sinf(a),2,rgb565(orb_rgb[5],1),(unsigned)(200*flow.burst));
        }
    }
    cost=(unsigned)(esp_timer_get_time()-now);
}
void muse_pixel_scale(uint16_t *dst,int stride,int x0,int x1,int y0,int y1){
    for(int y=y0;y<=y1;y++){
        const uint16_t *row=grid+(y*GRID/side)*GRID;
        for(int x=x0;x<=x1;x++) dst[x-x0]=row[x*GRID/side];
        dst+=stride;
    }
}
