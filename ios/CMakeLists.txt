cmake_minimum_required(VERSION 3.24)
project(BakuganMetal LANGUAGES C CXX OBJC OBJCXX)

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
    native/ios_romfs.c
)
target_include_directories(BakuganMetal PRIVATE "${PS3RECOMP_DIR}/libs/video" "${PS3RECOMP_DIR}/include")
target_link_libraries(BakuganMetal PRIVATE "-framework UIKit" "-framework MetalFX")
target_compile_options(BakuganMetal PRIVATE "$<$<COMPILE_LANGUAGE:OBJC>:-fobjc-arc>")
set(BAKUGAN_PORT_DIR "" CACHE PATH "Prepared game runner source for a local native build")
if(BAKUGAN_PORT_DIR)
    add_subdirectory("${BAKUGAN_PORT_DIR}/bakugan-recomp" game EXCLUDE_FROM_ALL)
    target_sources(BakuganMetal PRIVATE
        native/controller_monitor.m
        native/guest_port.cpp
        native/ios_tex_override.c
        native/movie_apple.mm
        native/save_picker.m
        native/sixaxis_motion.m
        native/touch_overlay.m)
    target_include_directories(BakuganMetal PRIVATE
        "${BAKUGAN_PORT_DIR}/bakugan-recomp" "${PS3RECOMP_DIR}/libs/system"
        "${PS3RECOMP_DIR}/libs/input" "${PS3RECOMP_DIR}/libs/codec")
    target_compile_definitions(BakuganMetal PRIVATE BAKUGAN_HAS_GUEST=1)
    target_compile_options(BakuganMetal PRIVATE "$<$<COMPILE_LANGUAGE:OBJCXX>:-fobjc-arc>")
    set_target_properties(BakuganMetal PROPERTIES OBJCXX_STANDARD 20 OBJCXX_STANDARD_REQUIRED YES)
    target_link_libraries(BakuganMetal PRIVATE "-framework AVFoundation" "-framework CoreHaptics" "-framework CoreMotion" "-framework GameController")
    # Static SPU registration uses constructors without symbol references.
    target_link_libraries(BakuganMetal PRIVATE "$<LINK_LIBRARY:WHOLE_ARCHIVE,BakuganRecomp>")
else()
    target_sources(BakuganMetal PRIVATE "${PS3RECOMP_DIR}/runtime/host/host_stubs.c")
    target_link_libraries(BakuganMetal PRIVATE ps3recomp_runtime)
endif()

set_target_properties(BakuganMetal PROPERTIES
    LINKER_LANGUAGE CXX
    MACOSX_BUNDLE_INFO_PLIST "${CMAKE_CURRENT_SOURCE_DIR}/native/Info.plist"
    XCODE_ATTRIBUTE_CODE_SIGNING_ALLOWED NO
)
