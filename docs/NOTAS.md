# Notas técnicas

## Tabla de algoritmos del APS
`/odm/etc/camera/config/oplus_camera_algo_switch_config` está cifrada; se descifra con
`oplus_cfg_decode.py` (emulación Unicorn de `libOplusSecurity.so`). Se entrega con el módulo
(`payload/odm_config` + bind mounts en `post-fs-data.sh`). Algoritmos pesados (`ai_sr`, `turbo_hdr`) cuelgan
el HAL (falta `libODNN.so`); `ice_ainr` + `merge_hdr` son estables. Config usada actualmente: "G"
(`blurless` + `yuvsr` activos).

## Zoom
- `CameraHWConfiguration.config` líneas 635/636/637: `ZoomValueList`, `custom.video.60fps.zoom.range`, `custom.video.zoom.range`.
- `MaxDigitalZoom` (línea 53): el HAL recorta `zoomRatio` a este valor y el zoom real es ≈ MaxDigitalZoom × 1.4167 (medido con `digital.zoom.ratio` del volcado: 17 → 8.03 (~24x), 34 → 16.05 (~48x)). Para 50x hace falta ≥ 36.
- `dumpsys media.camera` seguirá mostrando `zoomRatioRange` 10x: lo declara el HAL; el zoom superior lo hace la app/APS.
- La app cachea las características en `shared_prefs/com.oplus.ocs.camera.camera_characteristics_cache.xml`:
  borrarla tras cambiar rangos.

## Cámara lenta (resuelta)
La app crea una sesión constrained-high-speed (modo 1, 240 fps) con una superficie ImageReader YUV formato 35.
AOSP la rechaza en `SurfaceUtils.checkHighSpeedSurfaceFormat` y, después, en `checkConstrainedHighSpeedSurfaces`
(línea 310: "neither preview nor hardware video encoding surface"). Solución: módulo LSPosed
`kherio/oplus-camera-hfr-hook`, que anula ambas comprobaciones solo dentro de `com.oplus.camera`.
Con eso la sesión se crea y graba bien (el aviso de cameraserver "DataSpace override not allowed for format 0x23" es inocuo).

## Live Photo
SIGSEGV en hilos nativos del APS tras la captura Live. Sin backtrace; causa sin confirmar.

## Retrato
HAL `configure_streams -38` en la cámara 5.

## Zoom 50x — causa real del tope de 30x (resuelto)
`MaxDigitalZoom` (línea 53) = 10.0 y la tele ~3x daban 30x. Con `MaxDigitalZoom = 17.0` (más `ZoomValueList`, `custom.video.zoom.range`,
`[InsensorZoom] PreviewRange`, `scaleThresholdRatioRange` y `Range[2]` a 50) el zoom llega a 50x. `scripts/apply_hw_zoom.sh` lo aplica.

## Calidad con zoom alto
`ai_sr` (superresolución IA) necesita `libODNN.so` (referenciada en `libAlgoProcess.so` y en los file_contexts de SELinux),
pero NO está en ninguna partición de CPH2449 16.0.5.1301 (ni vendor, ni odm, ni system_ext). Sin ella `ai_sr` cuelga el HAL.
A más de 30x solo hay ampliación digital (`yuvsr` + `upscale`).

## Retrato trasero (aparcado) — lo que se sabe
1. Original: la app pide modo de operación `0x8010` (dual) y el caso `portrait_bokeh_case` (3 `capture_yuv` físicos: main/wide/tele).
   El HAL contesta `configure_streams -38`.
2. `camera_unit_config` con `portrait_bokeh_case = sat_photo_case` (P1): el HAL acepta la sesión con 0x8010, elige la pipeline
   `MultiCameraRealtime1` y el sensor no arranca (`CSL StreamOn error 9`, sin `CAM_START_DEV`; IFE `[12 pix]` en vez de `[15 pix]`).
3. Además `feature_operation_mode.portrait_mode.portrait_body_type` half/full_body = `8001` (P2): pipeline de una cámara, el HAL
   configura bien.
4. Preview congelado (`APS_MISS_FRAME`, cola de imágenes llena): el APS espera 2 flujos. Causas:
   - `mode_cameraType_sensor_number.portrait_mode.rear_sat` = "2" → ponerlo a "1" (P3) (foto normal usa 1 preview + 1 captura).
   - `aps_preview_configs`/`aps_capture_configs` de `portrait` id 0: `camera_num 2`, `preview_rtb`, `aps_algo_bokeh=1`
     → `tools/make_portrait_config.py` los sustituye por las entidades de `common` id 0.
5. Con 1-4 el preview de retrato funciona y la app dispara (8 RAW 4096x3072 llegan), pero el APS no completa la captura
   (`Hal_captureFail`, luego `cancelRequest -38` y la app cierra la sesión). No hay tombstone. El log del APS (`APS_ALOG`) está
   desactivado (no puede abrir `/data/vendor/cam_alog_*`), así que no se sabe por qué. Pendiente: activar APS_ALOG o hacer que
   la captura de retrato use el flujo `single_portrait` (el de la cámara frontal).

## Zoom: dónde estaba el tope real (nov 2026)
- El HAL recorta `android.control.zoomRatio` al valor de `MaxDigitalZoom` (línea 53 de `CameraHWConfiguration.config`).
  Medido con `dumpsys media.camera` (`com.oplus.digital.zoom.ratio` del último frame): 17 → 8.03 (~24x reales),
  34 → 16.05 (~48x). Zoom real ≈ MaxDigitalZoom × 1.4167 (con la tele ×3). Para 50x hace falta ≥ 36.
- La app sí envía 50.0 (`OCAM_ZoomUIManager: changeZoom`); la petición llega al HAL con 50.0 y el resultado vuelve recortado.
- `com.oplus.sat.tele.zoom.range` = `2.0,20.0` en `oplus_camera_aps_config` y `oplus_camera_config` (cifrados). Se subió a 60 con
  `tools/make_tele_range.py`; por sí solo no cambió el tope, pero se deja coherente.
- A 50x la imagen es un recorte de ~1/64 del fotograma de la tele: el grano/borrosidad es físico, no de la tabla de algoritmos.
- Apagar `upscale` en la tabla de algoritmos NO fue la causa del tope (se probó); `yuvsr` apagado (`algo_H1b`) es inocuo para el zoom.
