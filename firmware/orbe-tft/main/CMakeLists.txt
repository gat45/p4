idf_component_register(SRCS "main.c" "orbe_audio.c" "tft.cpp" "hi8561_driver.cpp"
    INCLUDE_DIRS "." "orbe"
    REQUIRES esp_driver_uart esp_driver_i2s esp_lcd esp_driver_i2c esp_driver_gpio esp_driver_ledc esp_hw_support esp_timer nvs_flash)

target_compile_options(${COMPONENT_LIB} PRIVATE -O2)
