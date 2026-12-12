cmake_minimum_required(VERSION 3.24)
project(BakuganMetal LANGUAGES C CXX OBJC)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "iOS")
    message(FATAL_ERROR "Configure with -DCMAKE_SYSTEM_NAME=iOS")
endif()

set(CMAKE_C_STANDARD 17)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED YES)
set(PS3RECOMP_DIR "" CACHE PATH "Prepared iOS toolkit source directory")
add_subdirectory("${PS3RECOMP_DIR}" ps3recomp EXCLUDE_FROM_ALL)

if(NOT TARGET ps3recomp_msl_translation)
    message(FATAL_ERROR "Build glslang and SPIRV-Cross for iOS")
endif()

add_executable(BakuganMetal MACOSX_BUNDLE
    native/main.m
    native/metal_probe.c
    "${PS3RECOMP_DIR}/runtime/host/host_stubs.c"
)
target_include_directories(BakuganMetal PRIVATE "${PS3RECOMP_DIR}/libs/video")
target_link_libraries(BakuganMetal PRIVATE ps3recomp_runtime
    "-framework UIKit" "-framework UniformTypeIdentifiers")
target_compile_options(BakuganMetal PRIVATE "$<$<COMPILE_LANGUAGE:OBJC>:-fobjc-arc>")
set_target_properties(BakuganMetal PROPERTIES
    LINKER_LANGUAGE CXX
    MACOSX_BUNDLE_INFO_PLIST "${CMAKE_CURRENT_SOURCE_DIR}/native/Info.plist"
    XCODE_ATTRIBUTE_CODE_SIGNING_ALLOWED NO
)
