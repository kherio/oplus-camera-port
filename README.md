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
| Live Photo | Broken (native SIGSEGV in the APS) |
| Portrait | Pending (HAL `configure_streams -38` on camera 5) |
| Macro | Works (needs the runtime-loaded `system_ext` libraries and camera data directories the module now adds) |
| Night mode | Not working: the shot is taken but the APS finds no `captureAlgoTriggerMode`, nothing is saved and the HAL stalls; enabling more APS algorithms makes normal photos hang or crashes the HAL |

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
- The companion hook module forces the pinch gesture on (`jg.b2.h()`) and limits the zoom bar (see the hook's README for the current cap).

Measured on device: stabilization stays active up to 5x. An earlier investigation (before the current
configs) saw the request keep `zoomRatio = 1.0` above 2x, with the mode limited to the main camera's in-sensor
crop; the exact reason the 5x range works now has not been traced.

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
