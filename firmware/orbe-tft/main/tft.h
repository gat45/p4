#pragma once
#include "esp_lcd_panel_ops.h"
enum { TFT_WIDTH = 540, TFT_HEIGHT = 1168 };
#ifdef __cplusplus
extern "C" {
#endif
esp_lcd_panel_handle_t tft_init(void);
#ifdef __cplusplus
}
#endif
