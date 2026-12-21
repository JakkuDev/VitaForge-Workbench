cmake_minimum_required(VERSION 3.16)

project(VitaRecompTestV02 C)

include("$ENV{VITASDK}/share/vita.cmake" REQUIRED)

add_executable(recomp_test_v02
    vita_main.c
    translated.c
    ../../samples/common/debugScreen.c
)

target_include_directories(recomp_test_v02 PRIVATE
    ../../samples/common
)

target_compile_options(recomp_test_v02 PRIVATE -O2)

target_link_libraries(recomp_test_v02
    SceDisplay_stub
)

vita_create_self(
    recomp_test_v02.self recomp_test_v02
)

vita_create_vpk(
    recomp_test_v02.vpk
    RECP00002
    recomp_test_v02.self
    VERSION "01.00"
    NAME "Recompilation Test v0.2"
)
