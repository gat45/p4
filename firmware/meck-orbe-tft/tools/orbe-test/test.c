#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include "OrbePage.c"
static lv_obj_t home, other, tileview, final, label, canvas, *screen=&home, *tile=&other;
static lv_timer_t timer;
static lv_event_t event;
static void (*on_delete)(lv_event_t *);
static bool off;
bool meck_screen_is_off(void) { return off; }
static unsigned painted, allocated, deleted;
static int64_t time_us=100000;
void *lv_malloc_zeroed(size_t n) { return calloc(1,n); }
void lv_free(void *p) { free(p); }
lv_obj_t *lv_obj_get_screen(lv_obj_t *p) { return p->screen; }
lv_obj_t *lv_screen_active(void) { return screen; }
lv_obj_t *lv_tileview_get_tile_act(lv_obj_t *p) { assert(p==&tileview); return tile; }
lv_obj_t *lv_label_create(lv_obj_t *p) { return &label; }
lv_obj_t *lv_canvas_create(lv_obj_t *p) { assert(p==&final); return &canvas; }
void lv_canvas_set_buffer(lv_obj_t *p, void *b, int w, int h, int fmt) { assert(p==&canvas && b && w==192 && h==192); }
void lv_obj_center(lv_obj_t *p) {}
void lv_obj_clear_flag(lv_obj_t *p,int f) {}
lv_display_t *lv_obj_get_display(lv_obj_t *p) { return NULL; }
int lv_display_get_horizontal_resolution(lv_display_t *p) { return 540; }
int lv_display_get_vertical_resolution(lv_display_t *p) { return 1168; }
void lv_image_set_scale(lv_obj_t *p, int scale) { assert(scale==512); }
void lv_obj_invalidate(lv_obj_t *p) { assert(p==&canvas); painted++; }
void lv_label_set_text(lv_obj_t *p,const char *s) {}
void lv_obj_set_style_text_color(lv_obj_t *p,int c,int s) {}
void lv_obj_align(lv_obj_t *p,int a,int x,int y) {}
int lv_color_white(void) { return 0; }
lv_timer_t *lv_timer_create(void (*cb)(lv_timer_t *),int d,void *p) { assert(d==200); timer=(lv_timer_t){cb,p}; return &timer; }
void *lv_timer_get_user_data(lv_timer_t *p) { return p->user; }
void lv_timer_pause(lv_timer_t *p) { p->callback=NULL; }
void lv_timer_delete(lv_timer_t *p) { deleted++; p->callback=NULL; }
void lv_obj_add_event_cb(lv_obj_t *p,void (*cb)(lv_event_t *),int e,void *u) { on_delete=cb; event.user=u; }
void *lv_event_get_user_data(lv_event_t *e) { return e->user; }
void *heap_caps_calloc(size_t n,size_t size,unsigned caps) { assert(caps&MALLOC_CAP_SPIRAM); allocated++; return calloc(n,size); }
size_t heap_caps_get_free_size(unsigned caps) { return caps&MALLOC_CAP_SPIRAM ? 25000000 : 160000; }
size_t heap_caps_get_total_size(unsigned caps) { return caps&MALLOC_CAP_SPIRAM ? 32000000 : 350000; }
size_t heap_caps_get_largest_free_block(unsigned caps) { return heap_caps_get_free_size(caps)/2; }
int64_t esp_timer_get_time(void) { return time_us+=250; }
int main(int argc, char **argv) {
 final.screen=&home;
 meck_orbe_page_create(&tileview,&final);
 timer.callback(&timer);
 assert(!allocated && !painted);
 tile=&final;
 uint16_t first[GRID*GRID];
 for(int i=0;i<50;i++){
   time_us+=200000;
   timer.callback(&timer);
   if(!i) memcpy(first,grid,sizeof(first));
 }
 assert(memcmp(first,grid,sizeof(first))!=0);
 unsigned lit=0;
 for(unsigned i=0;i<GRID*GRID;i++) lit+=grid[i]!=0;
 assert(lit>500 && lit<GRID*GRID);
 printf("pixels=%u bytes=%zu turn=%f population=%u\n",lit,sizeof(*engine),engine->angle,view.n);
 if(argc==2){
   FILE *out=fopen(argv[1],"wb");
   assert(out && fwrite(grid,1,sizeof(first),out)==sizeof(first));
   fclose(out);
 }
 assert(allocated==1 && painted==50 && engine->world.scored>0);
 off=true; timer.callback(&timer); assert(painted==50); off=false;
 screen=&other;
 timer.callback(&timer);
 assert(painted==50);
 on_delete(&event);
 assert(deleted==1 && !timer.callback);
 meck_orbe_page_create(&tileview,&final);
 screen=&home;
 time_us+=1000000;
 timer.callback(&timer);
 assert(allocated==1 && painted==51);
 on_delete(&event);
 free(engine);
 puts("TFT page activation, PSRAM, world scoring, pause and rebuild OK");
}
