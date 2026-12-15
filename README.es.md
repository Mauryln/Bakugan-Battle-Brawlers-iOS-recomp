<h1 align="center">Bakugan: Battle Brawlers</h1>

<p align="center"><strong>PS3 → iPhone &amp; iPad</strong> &nbsp;·&nbsp; ARM64 &nbsp;·&nbsp; Metal &nbsp;·&nbsp; BLES00758 PAL</p>

<p align="center">
  <a href="https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/actions/workflows/ios.yml"><img alt="Compilación de iOS Metal" src="https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/actions/workflows/ios.yml/badge.svg?branch=main"></a>
  <img alt="iOS and iPadOS 17+" src="https://img.shields.io/badge/iOS%20%2F%20iPadOS-17%2B-5752BD">
  <a href="LICENSE"><img alt="Licencia MIT" src="https://img.shields.io/badge/License-MIT-25765D"></a>
</p>

<p align="center">
  <a href="https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/releases/tag/v1.0.18"><strong>Descargar iOS v1.0.18</strong></a> &nbsp;·&nbsp;
  <a href="https://mauryln.github.io/Bakugan-Battle-Brawlers-iOS-recomp/"><strong>ROMFS Builder</strong></a> &nbsp;·&nbsp;
  <a href="#compilar-el-ipa-jugable">Compilar el IPA</a> &nbsp;·&nbsp;
  <a href="#instalar-y-jugar">Instalar y jugar</a> &nbsp;·&nbsp;
  <a href="README.md">English</a>
</p>

<p align="center">
  <a href="screenshots/mainscreen.jpg"><img width="570" alt="Pantalla de título en iPad con controles táctiles" src="screenshots/mainscreen.jpg"></a>
</p>

## Bakugan Metal

Este port experimental permite jugar a la edición europea de **Bakugan: Battle Brawlers** de PS3 de forma nativa en iPhone y iPad. [PS3Recomp](https://github.com/sp00nznet/ps3recomp) traduce los programas PPU y SPU de la consola a C y C++. El port compila ese código para ARM64 y utiliza Metal para dibujar el juego.

| Arena Aquos | Arena Haos |
| :---: | :---: |
| [![Apuntando en la arena Aquos](screenshots/aquos-arena.jpg)](screenshots/aquos-arena.jpg) | [![Preparando un lanzamiento en la arena Haos](screenshots/haos-arena.jpg)](screenshots/haos-arena.jpg) |

- **Gráficos** — Elige entre 720p, 1080p y 1440p, con reescalado MetalFX opcional y filtrado anisotrópico de hasta 16×.
- **Controles** — Juega con la pantalla táctil o un mando compatible. Para los movimientos de Sixaxis puedes usar el giroscopio, el stick derecho o ambos.
- **Partidas** — Haz una copia de tu progreso desde la app Archivos.

## Descargar y jugar

El lanzamiento jugable **`Bakugan-Battle-Brawlers-iOS-1.0.18.ipa`** (v1.0.18, build 27) está disponible en la [release iOS v1.0.18](https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/releases/tag/v1.0.18).

El IPA contiene los binarios de iOS reconstruidos a mano por el proyecto, el runtime Metal y las texturas HD incluidas. **No incluye datos del juego** y no está firmado: fírmalo con tu propio perfil que admita los [permisos necesarios](ios/native/Bakugan.entitlements) antes de instalarlo.

## Antes de empezar

Necesitas iOS o iPadOS 17 o posterior y una copia de tu disco europeo de PS3 **BLES00758**. Por ahora, el port de iOS solo admite esa edición.

| Qué necesitas | Cómo obtenerlo |
| --- | --- |
| Datos del juego · `romfs.img` | [Prepara tu ISO o carpeta en el navegador](https://mauryln.github.io/Bakugan-Battle-Brawlers-iOS-recomp/) |
| Aplicación jugable · `Bakugan-Battle-Brawlers-iOS-1.0.18.ipa` | [Descargar de la release iOS v1.0.18](https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/releases/tag/v1.0.18) |

> [!IMPORTANT]
> El IPA público de [GitHub Actions](https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp/actions/workflows/ios.yml) solo sirve para probar el launcher y el renderizador Metal. No ejecuta el juego, aunque instales `romfs.img`. Usa el IPA de la release o [compílalo tú mismo](#compilar-el-ipa-jugable).

## Preparar los datos del juego

1. Abre [ROMFS Builder](https://mauryln.github.io/Bakugan-Battle-Brawlers-iOS-recomp/) en Chrome o Edge de escritorio. Deja al menos 5 GB libres.
2. Selecciona una ISO de PS3 con los sectores del disco descifrados (ISO 9660 o Joliet), la carpeta `PS3_GAME` o su carpeta superior.
3. La página descifra el ejecutable original de BLES00758, verifica el ELF e inicia la descarga de `romfs.img` automáticamente. Mantén la pestaña abierta hasta que termine. Si el navegador bloquea la descarga, pulsa **Download again**.

Para el ejecutable cifrado, la página necesita conexión a internet para consultar la [tabla pública de RPCS3](https://github.com/RPCS3/rpcs3/blob/4e688e77212368e439317dfe913fb58ff9a1a10e/rpcs3/Crypto/key_vault.cpp). El navegador comprueba su SHA-256 antes de leerla. La petición usa una URL fija y no envía datos del juego. Si tu copia ya contiene el ELF verificado, se omite la consulta.

En **Offline options** puedes aportar tu `EBOOT.elf` o `key_vault.cs` local. Si falla el modo automático, también puedes usar el instalador de Windows.

Para generar el código nativo, descarga también el `EBOOT.elf` verificado y colócalo en `game/PS3_GAME/USRDIR/` en el repositorio del port de Windows.

El [extractor](docs/self.mjs) adapta el [instalador de Windows](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp/blob/main/installer/SelfExtract.cs). Todo se procesa en la pestaña. Se verifica la región, algunos archivos principales y el hash del ejecutable. No se comprueban todos los recursos. Las ISO divididas o con sectores cifrados no son compatibles.

Para usar la web localmente, clona el repositorio, ejecuta `python3 -m http.server 8000 --bind 127.0.0.1 --directory docs` y abre [localhost](http://127.0.0.1:8000/). Si ya tienes una carpeta con `USRDIR/EBOOT.elf`, también puedes empaquetarla desde la terminal.

```sh
python3 ios/tools/pack_romfs.py /path/to/PS3_GAME romfs.img --verify
```

## Compilar el IPA jugable

1. Sigue las secciones 1 a 3 de la [guía de compilación de Windows](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp/blob/49dc47733859aca5422c6a5adf60432a16dde419/docs/BUILD_FROM_SOURCE.md). Genera los archivos C y C++ de la edición PAL con tu ejecutable. Copia de forma privada los directorios completos `bakugan-recomp/recompiled` y `bakugan-recomp/spu`, incluidos los módulos de audio, al equipo de compilación.
2. En macOS instala Xcode con el SDK de iPhoneOS, Git, CMake 3.24 o posterior, Ninja, Python 3 y pkg-config. Comprueba que `xcrun --sdk iphoneos --show-sdk-path` devuelva la ruta del SDK.
3. Clona el repositorio y sustituye las dos rutas por las tuyas. El script descarga las dependencias y aplica los parches en su propio directorio de compilación.

```bash
git clone https://github.com/Mauryln/Bakugan-Battle-Brawlers-iOS-recomp.git
cd Bakugan-Battle-Brawlers-iOS-recomp
BAKUGAN_PPU_DIR="/private/path/bakugan-recomp/recompiled" \
BAKUGAN_SPU_DIR="/private/path/bakugan-recomp/spu" \
bash ios/tools/build.sh
```

El script busca `ppu_recomp.h`, `spu_workloads.c` y `spu_audio_overlays.c`. Define ambas rutas para generar **`dist/BakuganMetal-private.ipa`**. El IPA publicado en la release usa los binarios de iOS reconstruidos a mano por el proyecto. No se distribuyen en Git datos del disco, ejecutables del juego, perfiles de aprovisionamiento ni claves de firma.

### Instalar y jugar

Firma el IPA de la release o el compilado localmente con un perfil que admita los [permisos necesarios](ios/native/Bakugan.entitlements) de memoria y direccionamiento virtual ampliado. Instálalo y ábrelo una vez. En Archivos, copia `romfs.img` directamente en **En mi iPhone o iPad → Bakugan Battle Brawlers**. Vuelve a abrir la app e inicia el juego.

También puedes colocar el juego extraído en `game/PS3_GAME/` con `USRDIR/EBOOT.elf`. La app busca primero `romfs.img`. Antes de desinstalar, guarda una copia de `game/dev_hdd0/home/00000001/savedata/`.

### Compilación experimental en WSL

Usa tu SDK de dispositivo iPhoneOS y la biblioteca Darwin `libclang_rt.ios.a` de Xcode. Instala LLVM con Clang y `ld64.lld`, CMake, Ninja, Python 3, Git y pkg-config. Guarda la caché en el sistema de archivos de Linux.

```bash
BAKUGAN_IOS_SDK=/path/to/iPhoneOS.sdk \
BAKUGAN_IOS_BUILTINS=/path/to/libclang_rt.ios.a \
BAKUGAN_LLVM_BIN=/usr/lib/llvm-20/bin \
BAKUGAN_BUILD_ROOT="$HOME/.cache/bakugan-ios" \
BAKUGAN_PPU_DIR=/path/to/bakugan-recomp/recompiled \
BAKUGAN_SPU_DIR=/path/to/bakugan-recomp/spu \
bash ios/tools/build.sh
```

## Desarrollo

Ejecuta `BAKUGAN_CHECK_RUNNER=1 bash ios/tools/build.sh` sin definir las dos variables PPU y SPU para reproducir la compilación pública y la prueba de enlace sintética. El resultado sin firmar es `dist/BakuganMetal.ipa`. Para probar el juego en el dispositivo, comprueba el aviso de guardado, el menú, los vídeos con sonido y un combate.

[build.sh](ios/tools/build.sh) fija PS3Recomp en `a6d76c895f77eb30b90a806c830544e61821b77f` y el port de Windows en `49dc47733859aca5422c6a5adf60432a16dde419`. Las adaptaciones para iOS están en [ios/](ios/).

## Créditos y proyectos relacionados

- [Bakugan: Battle Brawlers para Windows y Linux](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp) aporta el código de ejecución del juego, el instalador y la guía original.
- [PS3Recomp](https://github.com/sp00nznet/ps3recomp) aporta las herramientas de recompilación y el entorno de ejecución.
- El [instalador de Bakugan NX](https://wiredlainn-afk.github.io/Bakugan-NX/) inspiró la preparación local desde el navegador.

Este proyecto independiente de fans no está afiliado a los editores del juego. La [licencia MIT](LICENSE) cubre el código del proyecto. Los recursos y las marcas del juego pertenecen a sus respectivos propietarios.
