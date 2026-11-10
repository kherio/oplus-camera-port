# oplus-camera-port

Módulo KernelSU/ReSukiSU (Hybrid Mount) que porta la cámara original de OnePlus
(`com.oplus.camera`, firmware CPH2449 / OxygenOS 16.0.5.1301) a un OnePlus 11 (OP594DL1)
con crDroid/AlphaDroid (Android 17).

**Este repo no contiene firmware, APKs ni librerías de OnePlus.** Solo las herramientas
y los parches; los ficheros propietarios los extraes tú de tu propio firmware.

## Estado
| Función | Estado |
|---|---|
| Foto trasera/frontal, vídeo, modo pro, flash | OK |
| Zoom hasta 50x (foto y vídeo) | OK |
| Foto en vivo (Live Photo) | Falla (SIGSEGV nativo en el APS) |
| Cámara lenta (240 fps) | OK, requiere el módulo LSPosed `oplus-camera-hfr-hook` |
| Retrato | Pendiente (HAL `configure_streams -38` en cámara 5) |
| Modo noche | Pendiente |

## Herramientas (`tools/`)
- `build_module.sh` — monta el zip del módulo desde el firmware extraído.
- `patch_apk.py` / `dex_rename.py` — parches al dex de la APK (`--max-zoom N` fija el tope de la app).
- `patch_sdk.py` — experimento sobre `com.oplus.camera.unit.sdk.jar` (cámara lenta; no necesario, vale el hook de LSPosed).
- `oplus_cfg_decode.py`, `make_algo_config.py` — descifra/cifra `oplus_camera_algo_switch_config`
  emulando `libOplusSecurity.so` (necesita `pip install unicorn`).
- `find_refs.py`, `dump_method.py` — búsqueda y volcado de métodos en dex.
- `scripts/apply_hw_zoom.sh` — sube el zoom máximo en tu `CameraHWConfiguration.config`.

## Zoom 50x en resumen
Hay que cambiar cuatro sitios, y los tres primeros no bastan solos:
1. APK: `patch_apk.py ... --max-zoom 50` (tope de la app).
2. `CameraHWConfiguration.config`: `ZoomValueList` (línea 635) y `custom.video.zoom.range` (637).
3. Mismo fichero: `[InsensorZoom]`, `scaleThresholdRatioRange` y `Range[2]` a 50.x.
4. Mismo fichero: **`MaxDigitalZoom`** (línea 53) = zoom_max / ~3 (tele 3x), p. ej. 17.0. Este era el tope real de 30x.
Después hay que borrar `shared_prefs/com.oplus.ocs.camera.camera_characteristics_cache.xml` de la app.
Ver `scripts/apply_hw_zoom.sh`.

## Uso rápido
```
./tools/patch_apk.py OplusCamera.apk OplusCamera_zoom50.apk --shim oplus-framework-oos16.jar --max-zoom 50
./scripts/apply_hw_zoom.sh CameraHWConfiguration.config cfg50.config 50
./tools/build_module.sh ~/ext --device-libs device_libs.txt --auto-deps \
    --apk OplusCamera_zoom50.apk --odm-config algo_switch_config --odm-camera cfg50.config
```
Más detalles en `docs/NOTAS.md`.
