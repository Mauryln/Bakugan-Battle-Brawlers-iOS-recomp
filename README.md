# Bakugan Metal

An experimental ARM64 iOS port of **Bakugan: Battle Brawlers** for the European PS3 release **BLES00758**. The app targets iPhone and iPad running iOS or iPadOS 17 or later.

**[Open ROMFS Builder](https://mauryln.github.io/metal-test/)** · [Build a playable IPA](#build-a-playable-ipa) · [Launcher CI](https://github.com/Mauryln/metal-test/actions/workflows/ios.yml)

Playing requires two things from your own disc dump. The `romfs.img` file supplies game data. A privately built IPA contains the runner and statically recompiled PPU and SPU code. The public Actions artifact only tests the launcher and Metal renderer.

## Prepare the game data

1. Open [ROMFS Builder](https://mauryln.github.io/metal-test/) in desktop Chrome or Edge with at least 5 GB of free space.
2. Select a PS3 ISO with decrypted disc sectors (ISO 9660 or Joliet), the extracted `PS3_GAME` folder, or its parent. Use one complete European dump.
3. If the executable is still encrypted, choose **Add file** and select your own installer `key_vault.cs` or matching decrypted `EBOOT.elf`. The builder reads literal ERK and RIV arrays from the local installer format. It never runs C# code. No keys are distributed.
4. Save `romfs.img`. If you need to generate native code, also download the verified `EBOOT.elf` and place it under `game/PS3_GAME/USRDIR/` in the Windows port checkout.

The [browser extractor](docs/self.mjs) adapts the [Windows installer](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp/blob/main/installer/SelfExtract.cs). All processing runs locally in the tab. The tool checks the title ID, selected core assets and the exact executable hash used by the runner. It does not verify every asset. Split ISOs and encrypted disc sectors are unsupported.

To run the same site locally, clone this repository, run `python3 -m http.server 8000 --bind 127.0.0.1 --directory docs` and open [localhost](http://127.0.0.1:8000/). To pack an already prepared folder from the command line, ensure it contains `USRDIR/EBOOT.elf` first.

```sh
python3 ios/tools/pack_romfs.py /path/to/PS3_GAME romfs.img --verify
```

## Build a playable IPA

1. Follow sections 1–3 of the [pinned Windows source guide](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp/blob/49dc47733859aca5422c6a5adf60432a16dde419/docs/BUILD_FROM_SOURCE.md) to generate the PAL lifts from your own executable. These are the C and C++ files generated from the PS3 programs. Keep the complete `bakugan-recomp/recompiled` and `bakugan-recomp/spu` trees, including audio overlays. Transfer both directories privately to the build machine.
2. Install Xcode with the iPhoneOS SDK, Git, CMake 3.24+, Ninja, Python 3 and pkg-config on macOS. Select the full Xcode developer directory and verify that `xcrun --sdk iphoneos --show-sdk-path` succeeds.
3. Clone the iOS source and set both absolute paths below. The build script fetches pinned source dependencies and applies the patches inside its own build directory.

```bash
git clone https://github.com/Mauryln/metal-test.git
cd metal-test
BAKUGAN_PPU_DIR="/private/path/bakugan-recomp/recompiled" \
BAKUGAN_SPU_DIR="/private/path/bakugan-recomp/spu" \
bash ios/tools/build.sh
```

The script checks for `ppu_recomp.h`, `spu_workloads.c` and `spu_audio_overlays.c`. Both path variables must be set to build **`dist/BakuganMetal-private.ipa`**. Keep this IPA private. No disc assets, proprietary lifts, provisioning profiles or signing keys belong in Git.

### Install and play

Sign the private IPA with a profile supporting the [required entitlements](ios/native/Bakugan.entitlements) for extended virtual addressing and increased memory. Install it on your device and launch once. In Files, copy `romfs.img` directly into **On My iPhone / iPad → Bakugan Battle Brawlers**. Reopen the app and start the game.

An extracted dump can instead go under `game/PS3_GAME/` with `USRDIR/EBOOT.elf`. The app looks for `romfs.img` first. Back up `game/dev_hdd0/home/00000001/savedata/` before uninstalling the app.

### Experimental WSL build

Use your own iPhoneOS device SDK and Darwin `libclang_rt.ios.a` from Xcode. Install LLVM with Clang and `ld64.lld`, CMake, Ninja, Python 3, Git and pkg-config. Keep the build cache on the Linux filesystem.

```bash
BAKUGAN_IOS_SDK=/path/to/iPhoneOS.sdk \
BAKUGAN_IOS_BUILTINS=/path/to/libclang_rt.ios.a \
BAKUGAN_LLVM_BIN=/usr/lib/llvm-20/bin \
BAKUGAN_BUILD_ROOT="$HOME/.cache/bakugan-ios" \
BAKUGAN_PPU_DIR=/path/to/bakugan-recomp/recompiled \
BAKUGAN_SPU_DIR=/path/to/bakugan-recomp/spu \
bash ios/tools/build.sh
```

## Development

Run `BAKUGAN_CHECK_RUNNER=1 bash ios/tools/build.sh` with both lift variables unset to reproduce the public launcher build and synthetic link test. The unsigned output is `dist/BakuganMetal.ipa`. The synthetic fixture cannot play the game. Test the save prompt, menu, movies with audio and a battle on hardware.

[build.sh](ios/tools/build.sh) pins PS3Recomp at `a6d76c895f77eb30b90a806c830544e61821b77f` and the Windows runner at `49dc47733859aca5422c6a5adf60432a16dde419`. The iOS adaptations live under [ios/](ios/).
