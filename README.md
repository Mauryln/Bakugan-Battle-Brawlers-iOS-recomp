# Bakugan Metal

Pruebas del port nativo de Bakugan para iPhone y iPad. El launcher, el backend Metal y la build de Apple viven en [ios/](ios/). La build de Windows se mantiene en el [repositorio original](https://github.com/Mauryln/Bakugan-Battle-Brawlers-PS3-recomp).

El IPA de [GitHub Actions](https://github.com/Mauryln/metal-test/actions) contiene un launcher ARM64 con una prueba sintética de RSX → Metal. El IPA se firma para el dispositivo después de descargarlo. El launcher puede localizar un dump externo. La ejecución de Bakugan exige compilar y enlazar los lifts PPU/SPU generados localmente con la copia del usuario.

## Referencia de código

La build iOS parte del runtime que acompaña al port jugable de Windows, con los cambios de plataforma bajo `ios/`. La instantánea se aplica sobre PS3Recomp `a6d76c895f77eb30b90a806c830544e61821b77f` en un checkout exclusivo de la build. Incluye el estado local del runtime del port con base Git `2c0539f` y excluye el experimento de I/O. La versión upstream [v0.20.0](https://github.com/sp00nznet/ps3recomp/releases/tag/v0.20.0) queda como referencia de integración para contrastar antes de actualizar, ya que cambiar el runtime de base también cambia los contratos RSX y SPURS del juego.
