cmake_minimum_required(VERSION 3.16)

project(VitaRecompTest C)

include("$ENV{VITASDK}/share/vita.cmake" REQUIRED)

add_executable(recomp_test
    vita_main.c
    translated.c
    ../samples/common/debugScreen.c
)

target_include_directories(recomp_test PRIVATE
    ../samples/common
)

target_link_libraries(recomp_test
    SceDisplay_stub
)

vita_create_self(recomp_test.self recomp_test)

vita_create_vpk(
    recomp_test.vpk
    RECP00001
    recomp_test.self
    VERSION "01.00"
    NAME "Recompilation Test"
)
