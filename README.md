<h1 align="center">Bakugan: Battle Brawlers</h1>

<p align="center"><strong>PS3 → iPhone &amp; iPad</strong> &nbsp;·&nbsp; ARM64 &nbsp;·&nbsp; Metal &nbsp;·&nbsp; BLES00758 PAL</p>

<p align="center">
  <a href="https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/actions/workflows/ios.yml"><img alt="iOS Metal build" src="https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/actions/workflows/ios.yml/badge.svg?branch=main"></a>
  <img alt="iOS and iPadOS 17+" src="https://img.shields.io/badge/iOS%20%2F%20iPadOS-17%2B-5752BD">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/License-MIT-25765D"></a>
</p>

<p align="center">
  <a href="https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/releases/tag/v1.0.18"><strong>Download iOS v1.0.18</strong></a> &nbsp;·&nbsp;
  <a href="https://mauryln.github.io/Bakugan-Battle-Brawlers-iOS-recomp/"><strong>ROMFS Builder</strong></a> &nbsp;·&nbsp;
  <a href="#build-a-playable-ipa">Build the IPA</a> &nbsp;·&nbsp;
  <a href="#install-and-play">Install &amp; play</a> &nbsp;·&nbsp;
  <a href="README.es.md">Español</a>
</p>

<p align="center">
  <a href="screenshots/mainscreen.jpg"><img width="570" alt="Bakugan title screen on iPad with the touch controller visible" src="screenshots/mainscreen.jpg"></a>
</p>

## Bakugan Metal

This experimental port runs the European PS3 release of **Bakugan: Battle Brawlers** natively on iPhone and iPad. [PS3Recomp](https://github.com/sp00nznet/ps3recomp) translates the PS3's PPU and SPU programs into C and C++ ahead of time. The iOS build compiles that code for ARM64 and renders the game through Metal.

| Aquos Arena | Haos Arena |
| :---: | :---: |
| [![Aiming across the blue Aquos arena](screenshots/aquos-arena.jpg)](screenshots/aquos-arena.jpg) | [![Lining up a throw in the Haos arena](screenshots/haos-arena.jpg)](screenshots/haos-arena.jpg) |

- **Graphics** — Choose 720p, 1080p or 1440p rendering, optional MetalFX upscaling and up to 16× anisotropic filtering.
- **Controls** — Play with the on-screen controls or a compatible controller. Map Sixaxis motion to the gyroscope, the right stick or both.
- **Saves** — Back up your progress directly from the Files app.

## Download and play

The playable release **`Bakugan-Battle-Brawlers-iOS-1.0.18.ipa`** (v1.0.18, build 27) is available from the [iOS v1.0.18 release](https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/releases/tag/v1.0.18).

The IPA contains the project's hand-rebuilt iOS binaries, Metal runtime and bundled HD textures. **It does not include game data**, and it is unsigned: sign it with your own profile that supports the [required entitlements](ios/native/Bakugan.entitlements) before installing.

## Before you start

You'll need iOS or iPadOS 17 or later and your own **BLES00758** disc dump. The iOS port currently supports the European release only.

| What you need | How to get it |
| --- | --- |
| Game data · `romfs.img` | [Prepare your ISO or folder in the browser](https://mauryln.github.io/Bakugan-Battle-Brawlers-iOS-recomp/) |
| Playable app · `Bakugan-Battle-Brawlers-iOS-1.0.18.ipa` | [Download from the iOS v1.0.18 release](https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/releases/tag/v1.0.18) |

> [!IMPORTANT]
> The public [GitHub Actions artifact](https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/actions/workflows/ios.yml) only tests the launcher and Metal renderer. It cannot run the game, even with `romfs.img` installed. Use the release IPA above or [build the IPA yourself](#build-a-playable-ipa).

## Prepare the game data

1. Open [ROMFS Builder](https://mauryln.github.io/Bakugan-Battle-Brawlers-iOS-recomp/) in desktop Chrome or Edge with at least 5 GB of free space.
2. Select a PS3 ISO with decrypted disc sectors (ISO 9660 or Joliet), the extracted `PS3_GAME` folder, or its parent. Use one complete European dump.
3. The builder decrypts the original BLES00758 executable, verifies the ELF and starts downloading `romfs.img` automatically. Leave the tab open until it finishes. If the browser blocks the download, use **Download again**.

The encrypted retail executable requires a connection to retrieve the [public RPCS3 table](https://github.com/RPCS3/rpcs3/blob/4e688e77212368e439317dfe913fb58ff9a1a10e/rpcs3/Crypto/key_vault.cpp). The browser checks its SHA-256 before reading it. The request uses a fixed URL and sends no game data. A verified ELF already present in the dump skips that request.

Under **Offline options**, you can supply a local `EBOOT.elf` or `key_vault.cs`. If automatic setup fails, the Windows installer fallback remains available.

If you need to generate native code, also download the verified `EBOOT.elf` and place it under `game/PS3_GAME/USRDIR/` in the Windows port checkout.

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
git clone https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp.git
cd Bakugan-Battle-Brawlers-iOS-recomp
BAKUGAN_PPU_DIR="/private/path/bakugan-recomp/recompiled" \
BAKUGAN_SPU_DIR="/private/path/bakugan-recomp/spu" \
bash ios/tools/build.sh
```

The script checks for `ppu_recomp.h`, `spu_workloads.c` and `spu_audio_overlays.c`. Both path variables must be set to build **`dist/BakuganMetal-private.ipa`**. The published release IPA uses the project's hand-rebuilt iOS binaries. No disc assets, game executables, provisioning profiles or signing keys are distributed in Git.

### Install and play

Sign the release or locally built IPA with a profile supporting the [required entitlements](ios/native/Bakugan.entitlements) for extended virtual addressing and increased memory. Install it on your device and launch once. In Files, copy `romfs.img` directly into **On My iPhone / iPad → Bakugan Battle Brawlers**. Reopen the app and start the game.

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

## Credits and related projects

- [Bakugan: Battle Brawlers for Windows and Linux](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp) provides the game runner, installer logic and original build guide.
- [PS3Recomp](https://github.com/sp00nznet/ps3recomp) provides the static recompilation tools and runtime.
- The [Bakugan NX installer](https://wiredlainn-afk.github.io/Bakugan-NX/) inspired the local browser workflow.

This independent fan project is unaffiliated with the game’s publishers. The [MIT license](LICENSE) covers the project code. Game assets and trademarks belong to their respective owners.
