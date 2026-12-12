#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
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

sdk="$(xcrun --sdk iphoneos --show-sdk-path)"
common=(
    -G Ninja -DCMAKE_BUILD_TYPE=Release
    -DCMAKE_SYSTEM_NAME=iOS "-DCMAKE_OSX_SYSROOT=$sdk"
    -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_OSX_DEPLOYMENT_TARGET=17.0
)
prefix="$out/prefix"

build_dependency() {
    local name="$1" repository="$2" revision="$3"
    shift 3
    local source="$out/$name"
    if [[ ! -d "$source/.git" ]]; then
        git clone --quiet --depth 1 --branch "$revision" "$repository" "$source"
    fi
    cmake -S "$source" -B "$out/$name-build" "${common[@]}" \
        "-DCMAKE_INSTALL_PREFIX=$prefix" "$@"
    cmake --build "$out/$name-build" --target install --parallel 3
}

build_dependency sdl2 https://github.com/libsdl-org/SDL.git release-2.32.10 \
    -DSDL_SHARED=OFF -DSDL_STATIC=ON -DSDL_TEST=OFF
build_dependency glslang https://github.com/KhronosGroup/glslang.git 16.2.0 \
    -DBUILD_SHARED_LIBS=OFF -DENABLE_OPT=OFF -DENABLE_GLSLANG_BINARIES=OFF -DGLSLANG_TESTS=OFF
build_dependency spirv-cross https://github.com/KhronosGroup/SPIRV-Cross.git vulkan-sdk-1.4.341.0 \
    -DSPIRV_CROSS_SHARED=OFF -DSPIRV_CROSS_CLI=OFF -DSPIRV_CROSS_ENABLE_TESTS=OFF

export PKG_CONFIG_LIBDIR="$prefix/lib/pkgconfig"
cmake -S "$root/ios" -B "$out/launcher" "${common[@]}" \
    "-DPS3RECOMP_DIR=$toolkit" "-DCMAKE_PREFIX_PATH=$prefix" \
    "-DCMAKE_IGNORE_PREFIX_PATH=/opt/homebrew" \
    -DCMAKE_FIND_ROOT_PATH_MODE_PACKAGE=BOTH -DCMAKE_FIND_ROOT_PATH_MODE_LIBRARY=BOTH \
    "-DSDL2_DIR=$prefix/lib/cmake/SDL2" "-Dglslang_DIR=$prefix/lib/cmake/glslang" "$@"
cmake --build "$out/launcher" --target BakuganMetal --parallel 3

app="$out/launcher/BakuganMetal.app"
xcrun lipo -verify_arch arm64 "$app/BakuganMetal"
if [[ -n "$(find "$app" \( -iname '*.elf' -o -iname '*.iso' -o -name PS3_GAME \) -print -quit)" ]]; then
    echo "Unexpected game data in the iOS bundle" >&2
    exit 1
fi
stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/Payload"
ditto "$app" "$stage/Payload/BakuganMetal.app"
ditto -c -k --keepParent "$stage/Payload" "$stage/BakuganMetal.ipa"
unzip -tq "$stage/BakuganMetal.ipa"
mv -f "$stage/BakuganMetal.ipa" "$root/dist/BakuganMetal.ipa"
