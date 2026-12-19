cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
set(PROJECT_VER "0.2.14-tft")
project(p4-recovery)

if(P4_LIVE_TABLE)
    add_compile_definitions(P4_LIVE_TABLE=1)
endif()
if(P4_LIVE_TEST)
    # Test-only guest identities for ESP-EMU fault injection.  Never enable
    # this flag in a production Recovery image: it intentionally permits the
    # synthetic watchdog guest used by live_watchdog_check.py.
    add_compile_definitions(P4_LIVE_TEST=1)
endif()
