#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
typedef struct Obj { struct Obj *screen; } lv_obj_t;
typedef struct Timer { void (*callback)(struct Timer *); void *user; } lv_timer_t;
typedef struct { void *user; } lv_event_t;
typedef int lv_display_t;
enum {LV_COLOR_FORMAT_RGB565, LV_EVENT_DELETE, LV_ALIGN_TOP_MID, LV_OBJ_FLAG_CLICKABLE=1, LV_OBJ_FLAG_SCROLLABLE=2};
void *lv_malloc_zeroed(size_t);
void lv_free(void *);
lv_obj_t *lv_obj_get_screen(lv_obj_t *);
lv_obj_t *lv_screen_active(void);
lv_obj_t *lv_tileview_get_tile_act(lv_obj_t *);
lv_obj_t *lv_label_create(lv_obj_t *);
lv_obj_t *lv_canvas_create(lv_obj_t *);
void lv_canvas_set_buffer(lv_obj_t *, void *, int, int, int);
void lv_obj_center(lv_obj_t *);
void lv_obj_clear_flag(lv_obj_t *, int);
lv_display_t *lv_obj_get_display(lv_obj_t *);
int lv_display_get_horizontal_resolution(lv_display_t *);
int lv_display_get_vertical_resolution(lv_display_t *);
void lv_image_set_scale(lv_obj_t *, int);
void lv_obj_invalidate(lv_obj_t *);
void lv_label_set_text(lv_obj_t *, const char *);
void lv_obj_set_style_text_color(lv_obj_t *, int, int);
void lv_obj_align(lv_obj_t *, int, int, int);
int lv_color_white(void);
lv_timer_t *lv_timer_create(void (*)(lv_timer_t *), int, void *);
void *lv_timer_get_user_data(lv_timer_t *);
void lv_timer_pause(lv_timer_t *);
void lv_timer_delete(lv_timer_t *);
void lv_obj_add_event_cb(lv_obj_t *, void (*)(lv_event_t *), int, void *);
void *lv_event_get_user_data(lv_event_t *);
