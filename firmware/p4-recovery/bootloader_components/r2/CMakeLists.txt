idf_component_register(SRCS "selector.c" REQUIRES bootloader_support esp_rom spi_flash hal)
target_include_directories(${COMPONENT_LIB} PRIVATE
    "${IDF_PATH}/components/bootloader_support/bootloader_flash/include"
    "${IDF_PATH}/components/bootloader_support/private_include")
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=bootloader_utility_load_boot_image" "-u __wrap_bootloader_utility_load_boot_image")
if(P4_LIVE_TABLE OR "${CONFIG_PARTITION_TABLE_CUSTOM_FILENAME}" STREQUAL "partitions-live.csv")
    target_compile_definitions(${COMPONENT_LIB} PRIVATE P4_LIVE_TABLE=1)
endif()
