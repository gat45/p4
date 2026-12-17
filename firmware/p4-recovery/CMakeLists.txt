cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
set(PROJECT_VER "0.2.5-tft")
project(p4-recovery)

if(P4_LIVE_TABLE)
    add_compile_definitions(P4_LIVE_TABLE=1)
endif()
