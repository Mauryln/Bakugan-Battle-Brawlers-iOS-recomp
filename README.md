# Bakugan Metal

Pruebas del port nativo de Bakugan para iPhone y iPad. El launcher, el backend Metal y la build de Apple viven en [ios/](ios/). La build de Windows se mantiene en el [repositorio original](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp).

El IPA de [GitHub Actions](https://github.com/Mauryln/metal-test/actions) contiene un launcher ARM64 con una prueba sintética de RSX → Metal. El IPA se firma para el dispositivo después de descargarlo. El launcher detecta los datos copiados a la carpeta `game` de la app. La ejecución de Bakugan exige compilar y enlazar los lifts PPU/SPU generados localmente con la copia del usuario.

## Probar el launcher

1. Descarga el artefacto `BakuganMetal-iOS-unsigned` de Actions y firma el IPA con tu perfil de desarrollo para el iPad o iPhone.
2. Abre **Bakugan Metal** y pulsa **Probar Metal**. La app comprueba un píxel de una superficie RSX y luego presenta un rectángulo azul en la vista Metal.
3. El primer arranque crea la carpeta `game`. En **Archivos → En mi iPad / En mi iPhone → Bakugan Metal → game**, copia el contenido de `recompdata/game` de Windows. El ejecutable descifrado debe quedar en `game/PS3_GAME/USRDIR/EBOOT.elf`. Al volver a Bakugan Metal se detecta automáticamente.

La app escribe `BakuganMetal.log` desde el primer arranque, en **Archivos → En mi iPad / En mi iPhone → Bakugan Metal**. Tras reproducir un problema, pulsa **Compartir log** o adjunta ese archivo desde Archivos. El registro incluye el escaneo de datos y la salida de la prueba Metal o del runner privado. Si supera 2 MiB, el siguiente arranque lo guarda como `BakuganMetal.previous.log`.

## Compilar la prueba privada de Bakugan

El build privado enlaza el runner ARM64 y tus lifts PPU/SPU de **BLES00758**. Usa Xcode con su SDK de iPhoneOS, CMake, Ninja, Python 3 y pkg-config en un Mac. Recibe los directorios de lifts generados por el [procedimiento del port original](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp/blob/49dc47733859aca5422c6a5adf60432a16dde419/docs/BUILD_FROM_SOURCE.md#3-generate-the-european-bles00758-lifts). Puedes generarlos en Windows y trasladarlos a un Mac privado. Conserva juntos los lifts PPU, los SPU de la región y los overlays de audio.

```bash
BAKUGAN_PPU_DIR=/ruta/privada/recompiled \
BAKUGAN_SPU_DIR=/ruta/privada/spu \
bash ios/tools/build.sh
```

El resultado es `dist/BakuganMetal-private.ipa`. Firma la build privada con un perfil que incluya las capacidades en [Bakugan.entitlements](ios/native/Bakugan.entitlements). Una vez detectados los datos de `game`, pulsa **Abrir Bakugan**. Conserva ese IPA para uso privado, ya que contiene código recompilado de tu copia. Las partidas se escriben en el contenedor de la app.

### Compilación local experimental desde WSL

Usa un SDK de dispositivo `iPhoneOS*.sdk` extraído de tu copia de Xcode, junto con `libclang_rt.ios.a` de su toolchain. [La guía de xtool](https://xtool.sh/documentation/xtool/installation-linux/) describe cómo extraer el SDK desde el archivo oficial de Apple. El build CMake usa Clang, el linker Mach-O `ld64.lld` y las herramientas de archivos estáticos de LLVM. Usa un directorio de trabajo dentro del filesystem de WSL para compilar.

```bash
BAKUGAN_IOS_SDK=/ruta/iPhoneOS.sdk \
BAKUGAN_IOS_BUILTINS=/ruta/libclang_rt.ios.a \
BAKUGAN_LLVM_BIN=/usr/lib/llvm-18/bin \
BAKUGAN_BUILD_ROOT="$HOME/.cache/bakugan-ios" \
BAKUGAN_PPU_DIR=/mnt/c/Users/Varelis/Proyects/ps3recomp-performance/bakugan-recomp/recompiled \
BAKUGAN_SPU_DIR=/mnt/c/Users/Varelis/Proyects/ps3recomp-performance/bakugan-recomp/spu \
bash ios/tools/build.sh
```

El chequeo de Actions enlaza el runner con un lift sintético del toolkit. La prueba del juego real requiere hardware y el dump. Entrada y PCM usan SDL, las películas MP4 usan AVPlayer con los callbacks Sail del port, y las partidas usan un selector UIKit. Queda por comprobar el comportamiento de esas rutas y la paridad visual con Windows en ambos dispositivos. Valida primero el aviso de guardado, el menú y la primera película, antes de comparar la arena.

## Referencia de código

La build iOS parte del runtime que acompaña al port jugable de Windows, con los cambios de plataforma bajo `ios/`. La instantánea se aplica sobre PS3Recomp `a6d76c895f77eb30b90a806c830544e61821b77f` en un checkout exclusivo de la build. Incluye el estado local del runtime del port con base Git `2c0539f` y excluye el experimento de I/O. La versión upstream [v0.20.0](https://github.com/sp00nznet/ps3recomp/releases/tag/v0.20.0) queda como referencia de integración para contrastar antes de actualizar, ya que cambiar el runtime de base también cambia los contratos RSX y SPURS del juego.
