# oplus-camera-port

KernelSU / ReSukiSU / FinaSU module (Hybrid Mount compatible) that ports the stock OnePlus camera
(`com.oplus.camera`, firmware CPH2449 / OxygenOS 16.0.5.1301) to a OnePlus 11 (OP594DL1)
running crDroid / AlphaDroid (Android 17).

**This repo does not contain any OnePlus firmware, APKs or libraries.** It only ships the tools
and the patches; you extract the proprietary files from your own firmware.

## Status
| Feature | Status |
|---|---|
| Rear/front photo, video (8K 24, 4K 30/60, 1080p 30/60), pro mode, flash, AI mode | Works |
| Zoom up to 70x | Works (tested in photo mode) |
| Slow motion | Works with the companion LSPosed module [oplus-camera-hfr-hook](https://github.com/kherio/oplus-camera-hfr-hook) |
| Super-steady video (ultra stabilization) | Works from 0.6x up to 5x, measured on a OnePlus 11 (needs the patched APK + the hook module), see below |
| Live Photo | Not working: the app calls `android.media.ImageReader.nativeGetConsumer`, which only OxygenOS' framework has (see below) |
| Portrait | Pending (HAL `configure_streams -38` on camera 5) |
| Macro | Works (needs the runtime-loaded `system_ext` libraries and camera data directories the module now adds) |
| Night mode | Not working: the shot is taken but nothing is saved and the camera stalls (see below) |

## Modes that do not work, and why
Findings from logcat on a OnePlus 11 (crDroid, OxygenOS 16 camera). They are limits of the ROM or the vendor stack, not of a missing file in this module.

**Night mode.** The failure comes in layers:
1. With the module as shipped, the APS finds no capture algorithm (`getCaptureAlgoTriggerMode(): not found captureAlgoTriggerMode`, `can't find pipeline: pfV1Module`), so no JPEG is produced. Setting `ro.oplus.camera.defercap.support=1` and `ro.oplus.camera.defercap.all.quick.visible.support=1` (set by the OxygenOS/Resurrected build) makes that error go away.
2. After that, the camera HAL aborts: `libcamxfdengine.so` (face detection) triggers an integer add overflow, and `camera.qcom.so` is built with UBSan in abort mode (`__ubsan_handle_add_overflow_minimal_abort`). Turning those handlers into a plain `return` stops the abort.
3. The camera then stalls instead: the preview stops returning results and `Camera3-Device` reports `In-flight list too large`, so the shot is never saved. The log shows ArcSoft SAT `GetLDCGridData: [ARC_SAT] LDCGridData is NULL` followed by the EVA assertion `PackIcaGrid: Assertion failed: transformDefinedOn.heightLines > 0` right before the stall, **but the same two errors also appear in the normal photo preview, which works**, so they are not proven to be the cause. The real reason for the stall is not known.
Enabling more algorithms in `oplus_camera_algo_switch_config` does not help: with `turbo_hdr`, `superphoto` and `yuvsr` on, normal photos hang as well. `libAlgoProcess.so`, `distortionParams.bin` and `arcsat_fusion.config` are identical to Resurrected Remix, where the mode works, so the missing piece is somewhere else and has not been found.

**Live Photo.** `OCAM_LivePhotoPresenter: attachImageBufferToBufferQueue failed`, caused by `NoSuchMethodException: android.media.ImageReader.nativeGetConsumer`. That method exists only in OxygenOS' framework; a module cannot add it.

**Portrait.** The HAL rejects the stream configuration (`configure_streams -38` on camera 5). Not analysed further.

## Front camera and the APS algorithms

The front camera runs the APS algorithms listed for `common` / entity `id 1` in `oplus_camera_algo_switch_config`. Two findings from on-device tests:

- **`face_rectify` can crash the camera app.** On 0.6.2, taking selfies sometimes ended with `SIGSEGV` (null read, fault address `0x28`) in `OcamFaceRectifyV3::faceDetectProcess` (`libAlgoInterface.so`), called from `APSCaptureModeManager::workRoutine` in `libAlgoProcess.so`. The cause of the null pointer is not known (a face detector result that is not checked is only a guess). With `face_rectify` turned off for the front camera, 7 consecutive selfies were saved without a crash. That is good evidence, not proof. The trade-off is that selfies lose the face distortion correction at the edges of the frame.
- **Do not turn on the multi-frame algorithms for the front camera.** With `blurless`, `turbo_hdr` and `merge_hdr` on (and also with only `ai_deblur` and `portrait_supernight` added), the shutter sends a 9-frame bracketed request (`captureType:17`, `bUseAEBracketing:1`) and the HAL answers `process_capture_request ... Function not implemented (-38)`. The camera app then kills itself (`The app may have received a hal error, camera app will kill self`). It is the same `-38` seen in Portrait and, most likely, in Night.

To change a flag use `tools/make_algo_config.py` (it decrypts the config with the device's own `libOplusSecurity.so`, edits it and encrypts it again, then checks the result):

```
python3 tools/make_algo_config.py libOplusSecurity.so oplus_camera_algo_switch_config -o new_config --mode common --ids 1 --off aps_algo_face_rectify
```

## Image quality options still to verify

None of these needs changes to the HAL or the algorithms, so the risk of a hang is low. They are **not tested yet**; the table says what the camera HAL of the OnePlus 11 advertises (from `dumpsys media.camera`, cameras 0 and 5), not what the app does with it.

| # | Check | What the HAL advertises | How to verify |
|---|---|---|---|
| 1 | 50 MP photo | Sensor IMX890 (QCFA, full mode 8192x6144), but standard JPEG/YUV/RAW outputs stop at 4096x3072 (12.6 MP) | Look for a "50MP" / high-resolution switch in Photo mode or settings; check the size in the gallery details |
| 2 | RAW in Pro mode | `RAW`, RAW10/12/16 at 4096x3072; vendor tags `com.oplus.custom.raw.size` list 8192x6144 and 8000x6000 | Turn on RAW / RAW+ in Pro mode; a `.dng` must be saved next to the JPEG; note its size |
| 3 | 10-bit and high-fps video | `DYNAMIC_RANGE_TEN_BIT`, P010 output, video HDR modes 0-4; high-speed 1080p 120/240, 720p up to 240, 4K 60/120 | Record 10 s in each quality the app offers (4K 30/60, 1080p 60, HDR / 10-bit / Dolby Vision, HEVC); note which ones are saved and which hang |
| 4 | HEIF / HEIC | `HEICEnabled=1`, `android.heic.info.supported`, but the app-side `libHeifEncoderWrapper.so` is missing | Pick HEIF in the settings and take a photo; if it fails, it is not saved |
| 5 | Real telephoto lenses | Logical camera 5 with physical cameras 2, 3 and 4 | Same scene at 1x, 2x, 3x and 6x in Photo mode; real lenses should keep more detail than a digital crop |
| 6 | Macro | Works | Compare a close-up in Macro with the same shot in Photo |

For any item that fails, clear the log first (`logcat -c`), repeat the action, then dump it (`logcat -d`) and look for `Fatal signal`, `Function not implemented (-38)` or `killCameraProcess`.

## Tools (`tools/`)
- `build_module.sh` - builds the module zip from the extracted firmware.
- `patch_apk.py` / `dex_rename.py` - dex patches for the APK (`--max-zoom N` sets the app's zoom cap).
- `force_true.py` - patches boolean/float getters in the APK, e.g. `'Lm5/e;->c()Z'` (allow zoom with super-steady
  video) or `'Lcls;->m()F=float:50.0'`; re-signs with the same key as `patch_apk.py`.
- `patch_sdk.py` - experiment on `com.oplus.camera.unit.sdk.jar` (slow motion; not needed).
- `oplus_cfg_decode.py`, `make_algo_config.py`, `make_tele_range.py` - decrypt/encrypt the `oplus_camera_*_config`
  files by emulating `libOplusSecurity.so` (needs `pip install unicorn`).
- `find_refs.py`, `dump_method.py` - search and dump methods in dex.
- `scripts/apply_hw_zoom.sh` - sets the maximum zoom in your `CameraHWConfiguration.config`.

## Zoom in a nutshell
Several places have to agree, and the first ones alone are not enough:
1. APK: `patch_apk.py ... --max-zoom N` (the app's cap).
2. `CameraHWConfiguration.config`: `ZoomValueList` and `custom.video.zoom.range`.
3. Same file: `[InsensorZoom] PreviewRange`, `scaleThresholdRatioRange` and `Range[2]` to `N.1`.
4. Same file: **`MaxDigitalZoom` = N**. The HAL exports it as `android.scaler.availableMaxDigitalZoom` and as
   the `zoomRatioRange`, and cameraserver clamps every `zoomRatio` to it. With 34 the image stopped at ~34x
   although the app asked for 50.
5. Delete `shared_prefs/com.oplus.ocs.camera.camera_characteristics_cache.xml` of the app.

Verify on the phone:
```
dumpsys media.camera | grep -A1 "android.scaler.availableMaxDigitalZoom (d0004)" | grep "\["
dumpsys media.camera | grep -A1 "android.control.zoomRatioRange (1002e)" | grep "\["
```
`scripts/apply_hw_zoom.sh` applies steps 2-4.

## Super-steady video up to 5x
The stock app only offers 0.6x/1x with super-steady video (mode `0x8028`, 1080p 60 fps, single camera).
To use it beyond 1x:
- APK: `force_true.py ... 'Lm5/e;->c()Z'` (`func_sat_tele_suit_with_super_eis`).
- The companion hook module (v0.32 or later) forces the pinch gesture on, keeps the zoom limit at 5x and fixes the
  app's zoom mapping, which returned 1.0 from 2x up in this mode (the preview was restarted with `zoomRatio = 1.0`
  and every later zoom change was ignored). With that fix the zoom ratio reaches the camera HAL up to 5x, also
  while recording; the video is saved. Details in the hook's README.

## Known pitfalls
- **Camera shows a generic name/icon, or does not open after the package was re-registered.** KernelSU's
  "kernel umount" hides module mounts from apps, so Settings/SystemUI/the camera see a 0-byte placeholder instead
  of the APK. The module runs `ksud feature set kernel_umount 0` in `post-fs-data.sh` on every boot
  (`ksud feature save` alone did not survive reboots). Per-app alternative: turn off "Umount modules" for
  `com.oplus.camera`, Settings, SystemUI and your launcher.
- **Camera is not installed at all after flashing the zip (`pm list packages com.oplus.camera` is empty).** Seen with
  `ksud` 1.8.2: the installer moves `system/odm`, `system/product` and `system/system_ext` to the module root and
  leaves symlinks in `system/`, and the built-in mounter then mounts nothing. `post-fs-data.sh` now puts the
  directories back into `system/` before the mount. If you hit this with an older module version, run once in a
  root shell: `cd /data/adb/modules/oplus_camera_port && rm system/odm system/product system/system_ext &&
  mv odm product system_ext system/` and reboot.
- **Zygisk Next ("Denylist Policy: Unmount Only") hides the module from third-party apps, including your launcher.**
  The camera itself opens and saves photos, but the launcher shows the generic robot icon and the class name
  `com.oplus.camera.Camera`, because it sees a 0-byte placeholder instead of the APK. This is a one-time manual step
  (`ksud` 1.8.2 has no command to set per-app umount): in your root manager app (FinaSU / ReSukiSU), open your launcher's profile and turn
  off **Umount modules**, then force-stop the launcher. Do the same for SystemUI and Settings if their icon is
  wrong. Check with `adb shell su -c "ls -l /proc/$(pidof PACKAGE)/root/product/app/OplusCamera"` (CMD), replacing
  `PACKAGE` with the launcher package (e.g. `com.teslacoilsw.launcher`): the APK must show 134473924 bytes, not 0.
  Zygisk Next and Vector can stay enabled with "Unmount Only"; any new launcher you install needs the same switch.
- Camera config files are bind-mounted from `payload/` by `post-fs-data.sh` (the installer drops `system/odm/etc`).
  To change one live, write into the module copy with `cat new > file` (keeps the inode), then restart
  `vendor.qti.camera.provider-service_64`.

## Quick start
```
./tools/patch_apk.py OplusCamera.apk OplusCamera_zoom70.apk --shim oplus-framework-oos16.jar --max-zoom 70
./scripts/apply_hw_zoom.sh CameraHWConfiguration.config cfg70.config 70
./tools/build_module.sh ~/ext --device-libs device_libs.txt --auto-deps \
    --apk OplusCamera_zoom70.apk --odm-config algo_switch_config --odm-camera cfg70.config
```
Class and method names in the patches are obfuscated and only valid for the camera app of
OxygenOS 16.0.5.1301. More details (in Spanish) in `docs/NOTAS.md`.
