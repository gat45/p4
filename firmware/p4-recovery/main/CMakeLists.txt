idf_component_register(SRCS "main.cpp"
                       PRIV_REQUIRES app_update esp_partition console esp_timer fatfs mbedtls nvs_flash)
if(P4_LIVE_TABLE)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE P4_LIVE_TABLE=1)
endif()
