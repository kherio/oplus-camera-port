# Notas técnicas

## Tabla de algoritmos del APS
`/odm/etc/camera/config/oplus_camera_algo_switch_config` está cifrada; se descifra con
`oplus_cfg_decode.py` (emulación Unicorn de `libOplusSecurity.so`). Se entrega con el módulo
(`payload/odm_config` + bind mounts en `post-fs-data.sh`). Algoritmos pesados (`ai_sr`, `turbo_hdr`) cuelgan
el HAL (falta `libODNN.so`); `ice_ainr` + `merge_hdr` son estables. Config usada actualmente: "G"
(`blurless` + `yuvsr` activos).

## Zoom
- `CameraHWConfiguration.config` líneas 635/636/637: `ZoomValueList`, `custom.video.60fps.zoom.range`, `custom.video.zoom.range`.
- `MaxDigitalZoom` (línea 53) × zoom de la tele (~3x) = tope real. Con 10.0 el máximo era 30x; con 17.0 llega a 50x.
- `dumpsys media.camera` seguirá mostrando `zoomRatioRange` 10x: lo declara el HAL; el zoom superior lo hace la app/APS.
- La app cachea las características en `shared_prefs/com.oplus.ocs.camera.camera_characteristics_cache.xml`:
  borrarla tras cambiar rangos.

## Cámara lenta
La app crea una sesión constrained-high-speed (modo 1, 240 fps) con superficie ImageReader formato 35;
AOSP `SurfaceUtils.checkHighSpeedSurfaceFormat` la rechaza. Hace falta un bypass a nivel de framework
(p. ej. hook LSPosed de esa comprobación acotado a `com.oplus.camera`).

## Live Photo
SIGSEGV en hilos nativos del APS tras la captura Live. Sin backtrace; causa sin confirmar.

## Retrato
HAL `configure_streams -38` en la cámara 5.
