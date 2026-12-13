#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
host="$(uname -s)"
case "$host" in
    Darwin)
        sdk="$(xcrun --sdk iphoneos --show-sdk-path)"
        ;;
    Linux)
        : "${BAKUGAN_IOS_SDK:?Set BAKUGAN_IOS_SDK to the iPhoneOS SDK extracted from your Xcode archive}"
        : "${BAKUGAN_IOS_BUILTINS:?Set BAKUGAN_IOS_BUILTINS to the Darwin libclang_rt.ios.a from the toolchain}"
        : "${BAKUGAN_LLVM_BIN:=/usr/lib/llvm-18/bin}"
        sdk="$(cd "$BAKUGAN_IOS_SDK" && pwd)"
        [[ -f "$sdk/SDKSettings.json" && -f "$sdk/usr/lib/libSystem.tbd" ]]
        [[ -f "$BAKUGAN_IOS_BUILTINS" ]]
        for executable in clang clang++ ld64.lld llvm-ar llvm-ranlib llvm-install-name-tool; do
            [[ -x "$BAKUGAN_LLVM_BIN/$executable" ]] || {
                echo "Missing LLVM tool: $BAKUGAN_LLVM_BIN/$executable" >&2
                exit 1
            }
        done
        if ! printf '#include <stdio.h>\n#import <UIKit/UIKit.h>\n' |
            "$BAKUGAN_LLVM_BIN/clang" --target=arm64-apple-ios17.0 -isysroot "$sdk" -fobjc-arc -x objective-c -fsyntax-only -; then
            echo "The selected iPhoneOS SDK headers do not compile with this Clang." >&2
            exit 1
        fi
        toolchain=("-DCMAKE_TOOLCHAIN_FILE=$root/ios/tools/wsl-ios.cmake"
            "-DBAKUGAN_LLVM_BIN=$BAKUGAN_LLVM_BIN"
            "-DBAKUGAN_IOS_BUILTINS=$BAKUGAN_IOS_BUILTINS")
        ;;
    *)
        echo "Build on macOS or Linux/WSL with an iPhoneOS SDK." >&2
        exit 1
        ;;
esac
out="${BAKUGAN_BUILD_ROOT:-$root/.build/ios}"
mkdir -p "$out" "$root/dist"
out="$(cd "$out" && pwd)"

base=a6d76c895f77eb30b90a806c830544e61821b77f
toolkit="$out/ps3recomp"
if [[ ! -d "$toolkit/.git" ]]; then
    git init -q "$toolkit"
    git -C "$toolkit" remote add origin https://github.com/sp00nznet/ps3recomp.git
    touch "$toolkit/.git/bakugan-ios-build"
fi
if [[ ! -f "$toolkit/.git/bakugan-ios-build" ]]; then
    echo "The toolkit path is not managed by this script: $toolkit" >&2
    exit 1
fi
if ! git -C "$toolkit" cat-file -e "$base^{commit}" 2>/dev/null; then
    git -C "$toolkit" fetch --depth 1 origin "$base"
fi
# Only this script-owned checkout receives the published source snapshot.
git -C "$toolkit" checkout -q --detach --force "$base"
git -C "$toolkit" apply --check --index "$root/ios/patches/bakugan-toolkit.patch"
git -C "$toolkit" apply --index --whitespace=nowarn "$root/ios/patches/bakugan-toolkit.patch"
python3 "$root/ios/tools/prepare_toolkit.py" "$toolkit"

common=(
    -G Ninja -DCMAKE_BUILD_TYPE=Release
    -DCMAKE_SYSTEM_NAME=iOS "-DCMAKE_OSX_SYSROOT=$sdk"
    -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=17.0
)
if [[ "$host" == Linux ]]; then
    common+=("${toolchain[@]}")
fi
prefix="$out/prefix"
jobs="${BAKUGAN_BUILD_JOBS:-3}"

build_dependency() {
    local name="$1" repository="$2" revision="$3"
    shift 3
    local source="$out/$name"
    if [[ ! -d "$source/.git" ]]; then
        git clone --quiet --depth 1 --branch "$revision" "$repository" "$source"
    fi
    if [[ "$host" == Linux && "$name" == sdl2 ]]; then
        # SDL's framework spelling relies on a case-insensitive SDK path.
        python3 -c 'from pathlib import Path; import sys
p = Path(sys.argv[1])
old = p.read_bytes()
new = old.replace(b"FRAMEWORK,Coremotion>", b"FRAMEWORK,CoreMotion>")
if new != old:
    p.write_bytes(new)' "$source/CMakeLists.txt"
    fi
    cmake -S "$source" -B "$out/$name-build" "${common[@]}" \
        "-DCMAKE_INSTALL_PREFIX=$prefix" "$@"
    cmake --build "$out/$name-build" --target install --parallel "$jobs"
}

build_dependency sdl2 https://github.com/libsdl-org/SDL.git release-2.32.10 \
    -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TEST=OFF
build_dependency glslang https://github.com/KhronosGroup/glslang.git 16.2.0 \
    -DBUILD_SHARED_LIBS=OFF -DENABLE_OPT=OFF -DENABLE_GLSLANG_BINARIES=OFF -DGLSLANG_TESTS=OFF
build_dependency spirv-cross https://github.com/KhronosGroup/SPIRV-Cross.git vulkan-sdk-1.4.341.0 \
    -DSPIRV_CROSS_SHARED=OFF -DSPIRV_CROSS_CLI=OFF -DSPIRV_CROSS_ENABLE_TESTS=OFF

export PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig"
build_app() {
    local app_build="$1"
    shift
    cmake -S "$root/ios" -B "$app_build" "${common[@]}" \
        "-DPS3RECOMP_DIR=$toolkit" "-DCMAKE_PREFIX_PATH=$prefix" \
        "-DCMAKE_IGNORE_PREFIX_PATH=/opt/homebrew" \
        -DCMAKE_FIND_ROOT_PATH_MODE_PACKAGE=BOTH -DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=BOTH \
        "-DSDL2_DIR=$prefix/lib/cmake/SDL2" "-Dglslang_DIR=$prefix/lib/cmake/glslang" \
        -DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG" -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG" \
        "$@"
    cmake --build "$app_build" --target BakuganMetal --parallel "$jobs"
}

prepare_port() {
    port_source="$out/game-source"
    local port_ref=49dc47733859aca5422c6a5adf60432a16dde419
    if [[ ! -d "$port_source/.git" ]]; then
        git init -q "$port_source"
        git -C "$port_source" remote add origin https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp.git
        touch "$port_source/.git/bakugan-ios-build"
    fi
    if [[ ! -f "$port_source/.git/bakugan-ios-build" ]]; then
        echo "The port source path is not managed by this script: $port_source" >&2
        exit 1
    fi
    if ! git -C "$port_source" cat-file -e "$port_ref^{commit}" 2>/dev/null; then
        git -C "$port_source" fetch --depth 1 origin "$port_ref"
    fi
    git -C "$port_source" checkout -q --detach --force "$port_ref"
    git -C "$port_source" apply --index --whitespace=nowarn "$root/ios/patches/bakugan-ios-runner.patch"
}

if [[ -n "${BAKUGAN_PPU_DIR:-}" || -n "${BAKUGAN_SPU_DIR:-}" ]]; then
    : "${BAKUGAN_PPU_DIR:?Set the path to your PAL PPU lift}"
    : "${BAKUGAN_SPU_DIR:?Set the path to your PAL SPU lift}"
    [[ -f "$BAKUGAN_PPU_DIR/ppu_recomp.h" ]]
    [[ -f "$BAKUGAN_SPU_DIR/spu_workloads.c" && -f "$BAKUGAN_SPU_DIR/spu_audio_overlays.c" ]]
    prepare_port
    app_build="$out/private"
    output_name=BakuganMetal-private
    build_app "$app_build" "-DBAKUGAN_PORT_DIR=$port_source" "-DRECOMP_DIR=$BAKUGAN_PPU_DIR" \
        "-DSPU_DIR=$BAKUGAN_SPU_DIR" -DBAKUGAN_REGION=EU "$@"
else
    app_build="$out/launcher"
    output_name=BakuganMetal
    build_app "$app_build" -DBAKUGAN_PORT_DIR= "$@"
fi
app="$app_build/BakuganMetal.app"
if [[ -n "$(find "$app" \( -iname '*.elf' -o -iname '*.iso' -o -name PS3_GAME \) -print -quit)" ]]; then
    echo "Unexpected game data in the iOS bundle" >&2
    exit 1
fi
if [[ -z "${BAKUGAN_APP_ICON:-}" ]]; then
    for candidate in \
        "$root/pictures/icon/icon.jpg" \
        "$root/pictures/icon/icon.png" \
        "${port_source:-}/bakugan-recomp/assets/game_icon.png"; do
        if [[ -f "$candidate" ]]; then
            export BAKUGAN_APP_ICON="$candidate"
            break
        fi
    done
fi
python3 "$root/ios/tools/package_ipa.py" "$app" "$root/dist/$output_name.ipa"

if [[ "${BAKUGAN_CHECK_RUNNER:-0}" == 1 ]]; then
    prepare_port
    smoke="$out/smoke"
    mkdir -p "$smoke"
    python3 "$toolkit/tools/make_smoke_elf.py" --out "$smoke/smoke.elf" --header "$smoke/ppu_recomp.h"
    cp "$toolkit/runtime/ppu/tests/smoke/smoke_recomp.c" "$smoke/"
    python3 "$root/ios/tools/prepare_runner_fixture.py" "$port_source/bakugan-recomp" "$smoke"
    build_app "$out/runner-link-check" "-DBAKUGAN_PORT_DIR=$port_source" "-DRECOMP_DIR=$smoke" \
        -DPORT_ENABLE_SPU=OFF -DBAKUGAN_REGION=EU
fi
