#!/usr/bin/env bash
# build_module.sh — monta el módulo "OnePlus Camera Port" desde el firmware extraído.
#
# Uso:
#   ./build_module.sh ~/ext [--device-libs device_libs.txt] [--auto-deps] [--overlay]
#
#   --device-libs F  lista de librerías de tu móvil (la genera device_info.sh); sirve
#                    para saber qué dependencias nativas faltan de verdad en tu ROM
#   --auto-deps      copia al módulo las dependencias que falten y estén en el firmware
#   --apk F          usa este APK (el parcheado con patch_apk.py) en vez del original
#   --sdk-jar F      usa este com.oplus.camera.unit.sdk.jar (el parcheado con patch_sdk.py)
#   --overlay        incluye también OplusCameraBigBallConfigOverlay.apk (opcional)
#   --odm-config F   entrega F (p. ej. oplus_camera_algo_switch_config modificado) en
#                    /odm/etc/camera/config/ de tu ROM; se puede repetir
#   --odm-camera F   igual, pero en /odm/etc/camera/ (p. ej. CameraHWConfiguration.config); repetible
#
# Requiere: bash 4+, zip, unzip, readelf (sudo apt install zip unzip binutils)
set -Eeuo pipefail
# Nunca abortar en silencio: si algo falla, dice en qué línea y qué comando.
trap 'echo "ERROR en la línea $LINENO: $BASH_COMMAND" >&2' ERR

EXT=""; DEVLIBS=""; AUTO=0; OVERLAY=0; PATCHED=""; SDKJAR=""; ODMCFG=(); ODMCAM=()
while [ $# -gt 0 ]; do
  case "$1" in
    --device-libs) DEVLIBS="${2:?falta el fichero de --device-libs}"; shift 2 ;;
    --auto-deps) AUTO=1; shift ;;
    --overlay) OVERLAY=1; shift ;;
    --apk) PATCHED="${2:?falta el fichero de --apk}"; shift 2 ;;
    --sdk-jar) SDKJAR="${2:?falta el fichero de --sdk-jar}"; shift 2 ;;
    --odm-config) ODMCFG+=("${2:?falta el fichero de --odm-config}"); shift 2 ;;
    --odm-camera) ODMCAM+=("${2:?falta el fichero de --odm-camera}"); shift 2 ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    -*) echo "Opción desconocida: $1" >&2; exit 1 ;;
    *) if [ -z "$EXT" ]; then EXT="$1"; shift; else echo "Argumento sobrante: $1" >&2; exit 1; fi ;;
  esac
done
[ -n "$EXT" ] || { echo "Uso: $0 <carpeta_ext> [--device-libs F] [--auto-deps] [--overlay]" >&2; exit 1; }
[ -d "$EXT" ] || { echo "No existe la carpeta $EXT" >&2; exit 1; }
EXT="$(cd "$EXT" && pwd)"
[ -z "$DEVLIBS" ] || [ -f "$DEVLIBS" ] || { echo "No existe $DEVLIBS" >&2; exit 1; }

for c in zip unzip readelf; do
  command -v "$c" >/dev/null 2>&1 || { echo "Falta '$c' (sudo apt install zip unzip binutils)" >&2; exit 1; }
done

VERSION="v0.1"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD="$HERE/build"
STAGE="$BUILD/module"
ZIP="$BUILD/OplusCameraPort_${VERSION}.zip"
MAN="$BUILD/manifest.txt"
REPORT="$BUILD/deps_report.txt"
TMP="$BUILD/tmp"

APK="$EXT/my_product/app/OplusCamera/OplusCamera.apk"
[ -f "$APK" ] || { echo "No encuentro $APK" >&2; exit 1; }
if [ -n "$PATCHED" ]; then
  [ -f "$PATCHED" ] || { echo "No existe $PATCHED" >&2; exit 1; }
  PATCHED="$(cd "$(dirname "$PATCHED")" && pwd)/$(basename "$PATCHED")"
fi

rm -rf "$BUILD"
mkdir -p "$STAGE" "$TMP/apklibs"
: > "$MAN"; : > "$REPORT"

put() { # put <origen> <directorio destino dentro del módulo>
  local src="$1" dst="$STAGE/$2"
  if [ ! -e "$src" ]; then echo "AVISO: no existe ${src#"$EXT"/}" >&2; return 1; fi
  mkdir -p "$dst"
  cp -f "$src" "$dst/"
  printf '%s -> %s/%s\n' "${src#"$EXT"/}" "$2" "$(basename "$src")" >> "$MAN"
}

echo "== 1. Aplicación (sin oat/odex/vdex: ART los regenerará para tu Android) =="
put "$APK" system/product/app/OplusCamera
if [ -n "$PATCHED" ]; then
  cp -f "$PATCHED" "$STAGE/system/product/app/OplusCamera/OplusCamera.apk"
  echo "   APK parcheado: $PATCHED"
fi

# Las clases com.oplus.wrapper.* renombradas llaman a APIs ocultas: la app necesita estar
# en la lista blanca (solo se lee desde /system_ext/etc/sysconfig, no desde /product).
mkdir -p "$STAGE/system/system_ext/etc/sysconfig"
cat > "$STAGE/system/system_ext/etc/sysconfig/oplus_camera_port.xml" <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<config>
    <hidden-api-whitelisted-app package="com.oplus.camera" />
</config>
XML

echo "== 2. Permisos y librerías compartidas de la cámara =="
PERM_SRC="$EXT/my_product/product_overlay/etc/permissions"
FW_SRC="$EXT/my_product/product_overlay/framework"
put "$PERM_SRC/com.oplus.camera.unit.sdk_product.xml" system/product/etc/permissions || true
put "$PERM_SRC/oplus_camera_default_grant_permissions_list.xml" system/product/etc/permissions || true
if [ -n "$SDKJAR" ]; then
  [ -f "$SDKJAR" ] || { echo "No existe $SDKJAR" >&2; exit 1; }
  mkdir -p "$STAGE/system/product/framework"
  cp -f "$SDKJAR" "$STAGE/system/product/framework/com.oplus.camera.unit.sdk.jar"
  echo "(parcheado: $SDKJAR) -> system/product/framework/com.oplus.camera.unit.sdk.jar" >> "$MAN"
else
  put "$FW_SRC/com.oplus.camera.unit.sdk.jar" system/product/framework || true
fi
put "$FW_SRC/com.oplus.camera.unit.sdk.adapter.jar" system/product/framework || true

# Librerías JNI que cargan las clases del SDK (viven en /product/framework y su linker solo
# mira las lib64 del sistema, no las del APK): todo my_product/lib64 salvo lo que ya tenga tu ROM.
nj=0; nj_skip=0
if [ -d "$EXT/my_product/lib64" ]; then
  for f in "$EXT"/my_product/lib64/*.so; do
    [ -f "$f" ] || continue
    b="$(basename "$f")"
    if [ -n "$DEVLIBS" ] && grep -qE "/$b\$" "$DEVLIBS"; then nj_skip=$((nj_skip+1)); continue; fi
    put "$f" system/product/lib64 && nj=$((nj+1))
  done
fi
echo "   my_product/lib64: $nj librerías copiadas al módulo, $nj_skip ya estaban en tu ROM"

# libOplusSecurity.so descifra /odm/etc/camera/config/oplus_camera_config (sin ella la app se queda
# sin configuración y arranca en modo APS 2 con la vista previa negra). La carga desde el namespace
# "sphal", que solo busca en /odm y /vendor.
# Librerías de /odm/lib64 que la app carga por ruta absoluta o desde el namespace "sphal" y que tu
# odm no trae: libOplusSecurity (config cifrada), libImplicitWatermark / libai_perception_scene_detect
# (el APS las pide a /odm/lib64) y las de algoritmos de cámara de OnePlus.
ODM_LIBS="${ODM_LIBS:-libOplusSecurity.so libImplicitWatermark.so libai_perception_scene_detect.so libAncHumanDoubleExposure.so libAncHumanRetain.so libAncHumanSegFigureFusion.so libEISLive.so libSwYokinScale.so libstblur_api.so libstblur_capture_api.so libtensorflowlite_oplus.so}"
for lib in $ODM_LIBS; do
  if [ -n "$DEVLIBS" ] && grep -qxF "/odm/lib64/$lib" "$DEVLIBS"; then
    echo "   $lib ya está en /odm/lib64 de tu ROM"; continue
  fi
  src="$EXT/odm/lib64/$lib"
  [ -f "$src" ] || src="$(find "$EXT" -type f -name "$lib" -path '*lib64*' 2>/dev/null | head -1)"
  if [ -n "$src" ] && [ -f "$src" ]; then
    put "$src" system/odm/lib64 && echo "   $lib añadida al módulo en /odm/lib64 (origen: ${src#"$EXT"/})"
  else
    echo "AVISO: $lib no está en ningún sitio de $EXT" >&2
  fi
done

# Configs de /odm/etc/camera/config modificadas por el usuario (p. ej. oplus_camera_algo_switch_config
# generado con make_algo_config.py). El módulo las superpone a las de tu ROM.
# El instalador de ReSukiSU descarta system/odm/etc, así que se guardan en payload/odm_config/ y un
# post-fs-data.sh las monta (bind) encima de las de /odm en cada arranque.
for f in "${ODMCFG[@]+"${ODMCFG[@]}"}"; do
  [ -f "$f" ] || { echo "No existe $f (--odm-config)" >&2; exit 1; }
  put "$f" payload/odm_config && echo "   $(basename "$f") -> payload/odm_config (se monta sobre /odm/etc/camera/config)"
done
for f in "${ODMCAM[@]+"${ODMCAM[@]}"}"; do
  [ -f "$f" ] || { echo "No existe $f (--odm-camera)" >&2; exit 1; }
  put "$f" payload/odm_camera && echo "   $(basename "$f") -> payload/odm_camera (se monta sobre /odm/etc/camera)"
done
# Always generated: it also repairs the module layout (see section 1 of the script).
{
  cat > "$STAGE/post-fs-data.sh" <<'PFD'
#!/system/bin/sh
# Runs before the module is mounted.
MODDIR=${0%/*}
LOG="$MODDIR/postfs.log"
{
  date

  # 1) Layout self-heal.
  # Some installers (ksud 1.8.x) move system/<part> to <part>/ in the module root and leave
  # symlinks in system/. The built-in mounter only mounts real directories under system/,
  # so nothing would be mounted (the camera would not even appear as installed).
  for part in odm product system_ext; do
    if [ -L "$MODDIR/system/$part" ] && [ -d "$MODDIR/$part" ] && [ ! -L "$MODDIR/$part" ]; then
      if rm "$MODDIR/system/$part" && mv "$MODDIR/$part" "$MODDIR/system/$part"; then
        echo "layout: moved $part back into system/"
        case "$part" in product|system_ext) ln -s "./system/$part" "$MODDIR/$part" ;; esac
      else
        echo "layout: FAILED to fix $part"
      fi
    fi
  done

  # 2) Bind-mount the patched camera configs over /odm, file by file.
  for pair in "payload/odm_config:/odm/etc/camera/config" "payload/odm_camera:/odm/etc/camera"; do
    for src in "$MODDIR"/${pair%%:*}/*; do
      [ -f "$src" ] || continue
      dst="${pair#*:}/$(basename "$src")"
      if [ ! -f "$dst" ]; then echo "missing $dst, skipped"; continue; fi
      chcon --reference="$dst" "$src" 2>&1
      chmod 644 "$src"
      umount "$dst" 2>/dev/null
      if mount --bind "$src" "$dst"; then echo "mounted $dst"; else echo "FAILED to mount $dst"; fi
    done
  done

  # 4) Camera runtime directories (APS alog / vendor RUS) that the stock OPlus init scripts create.
  for d in /data/vendor/cam_alog /data/vendor/camera_rus; do
    if [ ! -d "$d" ]; then
      mkdir -p "$d" && chown camera:camera "$d" && chmod 0777 "$d"
      chcon --reference=/data/vendor/camera_process "$d" 2>&1
      echo "created $d"
    fi
  done
  d=/data/system/camera_rus
  if [ ! -d "$d" ]; then
    mkdir -p "$d" && chown cameraserver:cameraserver "$d" && chmod 0777 "$d"
    chcon --reference=/data/system "$d" 2>&1
    echo "created $d"
  fi

  # 3) Keep KernelSU from unmounting modules for apps (otherwise Settings/SystemUI see an empty APK).
  KSUD=/data/adb/ksud; [ -x "$KSUD" ] || KSUD=ksud
  "$KSUD" feature set kernel_umount 0
} >> "$LOG" 2>&1
PFD
}

XML="$STAGE/system/product/etc/permissions/com.oplus.camera.unit.sdk_product.xml"
if [ -f "$XML" ]; then
  # Las rutas /my_product/... no existen en tu ROM: se reescriben a /product/...
  sed -i -E 's#/my_product/(product_overlay/)?framework/#/product/framework/#g; s#/my_product/#/product/#g' "$XML"
  echo "   Contenido de $(basename "$XML") tras reescribir rutas:"
  sed -n '1,40p' "$XML" | sed 's/^/     | /'
  # (con pipefail, un grep sin coincidencias no debe abortar el script)
  { grep -oE 'file="[^"]+"' "$XML" || true; } | sed -E 's/file="([^"]+)"/\1/' | while read -r f; do
    case "$f" in
      /product/*) if [ ! -f "$STAGE/system$f" ]; then echo "   AVISO: $f está declarado pero no está en el módulo"; fi ;;
    esac
  done
fi

echo "== 3. Librerías nativas propias de cámara en my_product =="
put "$EXT/my_product/lib64/libsingle_camera_bokeh_native.so" system/product/lib64 || true
put "$EXT/my_product/lib64/libsingle_camera_bokeh2_native.so" system/product/lib64 || true

if [ "$OVERLAY" -eq 1 ]; then
  echo "== 4. Overlay opcional =="
  put "$EXT/my_product/overlay/OplusCameraBigBallConfigOverlay/OplusCameraBigBallConfigOverlay.apk" \
      system/product/overlay/OplusCameraBigBallConfigOverlay || true
fi

echo "== 5. Qué declara el manifiesto de la app (para depurar) =="
{ unzip -p "$APK" AndroidManifest.xml 2>/dev/null | strings -e l; \
  unzip -p "$APK" AndroidManifest.xml 2>/dev/null | strings; } \
  | grep -E '^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$' | sort -u > "$BUILD/manifest_strings.txt" || true
grep -iE 'oplus|oneplus|heytap|coloros' "$BUILD/manifest_strings.txt" > "$BUILD/manifest_oplus.txt" || true
echo "   $(wc -l < "$BUILD/manifest_oplus.txt") cadenas oplus/oneplus en el manifiesto -> build/manifest_oplus.txt"

# Librerías compartidas definidas en el firmware cuyo nombre aparece en el manifiesto
grep -rhoE '<library name="[^"]+" file="[^"]+"' "$EXT"/*/etc/permissions "$EXT"/*/product_overlay/etc/permissions 2>/dev/null \
  | sed -E 's/<library name="([^"]+)" file="([^"]+)"/\1 \2/' | sort -u > "$TMP/libs_defined.txt" || true
: > "$BUILD/uses_library_candidates.txt"
while read -r name file; do
  [ -n "$name" ] || continue
  if grep -qxF "$name" "$BUILD/manifest_strings.txt"; then echo "$name $file" >> "$BUILD/uses_library_candidates.txt"; fi
done < "$TMP/libs_defined.txt"
echo "   $(wc -l < "$BUILD/uses_library_candidates.txt") librerías compartidas del firmware que la app nombra -> build/uses_library_candidates.txt"

echo "== 6. Dependencias nativas (NEEDED) =="
unzip -o -j -q "$APK" 'lib/arm64-v8a/*.so' -d "$TMP/apklibs" 2>/dev/null || true
echo "   $(find "$TMP/apklibs" -name '*.so' | wc -l) librerías dentro del APK"

core_re='^(libc|libm|libdl|liblog|libandroid|libjnigraphics|libEGL|libGLESv1_CM|libGLESv2|libGLESv3|libvulkan|libcutils|libutils|libbinder|libbinder_ndk|libnativewindow|libz|libc\+\+|libstdc\+\+|libOpenSLES|libmediandk|libcamera2ndk|libaaudio|libhwui|libnativehelper|libsync|libvndksupport|libdl_android|ld-android|libm_ndk|libRS)\.so$'

declare -A HAVE SEEN EXTLIB PARENT
# lo que ya existe en el móvil
if [ -n "$DEVLIBS" ]; then
  while read -r p; do
    if [ -n "$p" ]; then HAVE["${p##*/}"]=1; fi
  done < "$DEVLIBS"
fi
# lo que ya lleva el módulo / el APK
for f in "$TMP"/apklibs/*.so "$STAGE"/system/product/lib64/*.so; do
  if [ -f "$f" ]; then HAVE["$(basename "$f")"]=1; fi
done
# índice de librerías del firmware
find "$EXT" -type f -name '*.so' -path '*/lib64/*' 2>/dev/null > "$TMP/extlibs.txt" || true
while read -r p; do
  [ -n "$p" ] || continue
  EXTLIB["${p##*/}"]+="$p"$'\n'
done < "$TMP/extlibs.txt"

pick() { # elige la mejor copia del firmware para una librería
  local n="$1" line part first=""
  while read -r line; do
    [ -n "$line" ] || continue
    [ -n "$first" ] || first="$line"
    part="${line#"$EXT"/}"; part="${part%%/*}"
    case "$part" in system_ext|my_*) echo "$line"; return ;; esac
  done <<< "${EXTLIB[$n]:-}"
  echo "$first"
}

Q=()
for f in "$TMP"/apklibs/*.so "$STAGE"/system/product/lib64/*.so; do
  if [ -f "$f" ]; then Q+=("$f"); fi
done
i=0; nmiss=0; nskip=0; ncopy=0
while [ "$i" -lt "${#Q[@]}" ]; do
  f="${Q[$i]}"; i=$((i+1))
  while read -r n; do
    [ -n "$n" ] || continue
    [ -z "${SEEN[$n]:-}" ] || continue
    SEEN[$n]=1; PARENT[$n]="$(basename "$f")"
    if [[ $n =~ $core_re ]] || [ -n "${HAVE[$n]:-}" ]; then continue; fi
    src="$(pick "$n")"
    if [ -z "$src" ]; then
      if [ -n "$DEVLIBS" ]; then
        printf 'FALTA   %-48s (la pide %s) NO está en el firmware extraído\n' "$n" "${PARENT[$n]}" | tee -a "$REPORT"
        nmiss=$((nmiss+1))
      else nskip=$((nskip+1)); fi
      continue
    fi
    part="${src#"$EXT"/}"; part="${part%%/*}"
    case "$part" in
      system_ext|my_*)
        dest=system/product/lib64; [ "$part" = system_ext ] && dest=system/system_ext/lib64
        printf 'FALTA   %-48s (la pide %s) en firmware: %s\n' "$n" "${PARENT[$n]}" "${src#"$EXT"/}" | tee -a "$REPORT"
        nmiss=$((nmiss+1))
        if [ "$AUTO" -eq 1 ]; then
          put "$src" "$dest" && ncopy=$((ncopy+1))
          HAVE[$n]=1; Q+=("$src")
        fi ;;
      *)
        printf 'REVISAR %-48s (la pide %s) solo en %s: normalmente ya está en tu ROM\n' "$n" "${PARENT[$n]}" "$part" | tee -a "$REPORT" ;;
    esac
  done < <({ readelf -d "$f" 2>/dev/null || true; } | sed -n 's/.*Shared library: \[\(.*\)\]/\1/p')
done
echo "   faltantes con copia en el firmware: $nmiss | copiadas al módulo: $ncopy"
[ -n "$DEVLIBS" ] || echo "   (sin --device-libs no puedo saber qué trae ya tu ROM; ignoradas $nskip no localizadas)"

# Libraries the camera loads at run time (dlopen/JNI), so the DT_NEEDED scan above cannot see them.
# They live in /system_ext/lib64 of the OxygenOS firmware and are missing on AOSP ROMs; without them
# some modes (e.g. Macro) do not save the photo.
RUNTIME_EXT_LIBS="libsuperNight.oplus.so liboplusheifwriter.so libapssuspend-jni.oplus.so
libAPSClient-cmd-jni-extension.oplus.so libOplusStringJNI-extension.oplus.so
vendor.oplus.hardware.cameraMDM@1.0.so vendor.oplus.hardware.cameraextension-V1-ndk.so
vendor.oplus.hardware.sendextcamcmd-V2-ndk.so"
nrt=0
for lib in $RUNTIME_EXT_LIBS; do
  if [ -n "$DEVLIBS" ] && grep -qF "/$lib" "$DEVLIBS"; then
    echo "   $lib already in your ROM"; continue
  fi
  src="$(find "$EXT" -type f -name "$lib" -path '*system_ext/lib64*' 2>/dev/null | head -1)"
  if [ -n "$src" ]; then
    put "$src" system/system_ext/lib64 && nrt=$((nrt+1)) && echo "   $lib -> system/system_ext/lib64"
  else
    echo "   WARNING: $lib not found in the extracted firmware"
  fi
done
echo "   runtime-loaded system_ext libraries added: $nrt"

echo "== 7. Ficheros del módulo =="
cat > "$STAGE/module.prop" <<EOF
id=oplus_camera_port
name=OnePlus Camera Port (OnePlus 11)
version=$VERSION
versionCode=1
author=kherio
description=Cámara original de OnePlus (OxygenOS 16, CPH2449) para ROMs AOSP en el OnePlus 11. Experimental.
EOF

cat > "$STAGE/customize.sh" <<'EOF'
#!/system/bin/sh
ui_print "- OnePlus Camera Port"
ui_print "- Android SDK: $(getprop ro.build.version.sdk)"
[ -d /my_product ] && ui_print "- /my_product presente" || ui_print "- /my_product NO existe (normal en ROMs AOSP)"
set_perm_recursive "$MODPATH/system" 0 0 0755 0644
ui_print "- Reinicia para que el sistema detecte com.oplus.camera"
EOF

cat > "$STAGE/service.sh" <<'EOF'
#!/system/bin/sh
# Concede los permisos de ejecución a la cámara una vez y deja un log para depurar.
MODDIR=${0%/*}
FLAG="$MODDIR/.perms_done"
LOG="$MODDIR/service.log"
until [ "$(getprop sys.boot_completed)" = "1" ]; do sleep 5; done
sleep 10
# esperar a que el PackageManager responda (hasta ~5 min)
i=0
while ! pm path com.oplus.camera >/dev/null 2>&1; do
  i=$((i+1)); [ $i -gt 60 ] && break; sleep 5
done
{
  date
  pm path com.oplus.camera
  if [ ! -f "$FLAG" ] && pm path com.oplus.camera >/dev/null 2>&1; then
    for p in android.permission.CAMERA android.permission.RECORD_AUDIO \
             android.permission.ACCESS_FINE_LOCATION android.permission.ACCESS_COARSE_LOCATION \
             android.permission.READ_MEDIA_IMAGES android.permission.READ_MEDIA_VIDEO \
             android.permission.POST_NOTIFICATIONS; do
      pm grant com.oplus.camera "$p" 2>&1
    done
    touch "$FLAG"
  fi
} >> "$LOG" 2>&1
EOF

cat > "$STAGE/system.prop" <<'EOF'
# Propiedades ro.oplus.* que pida la app. Se rellena al iterar con logcat.
# El firmware OxygenOS lo fija en system build.prop ("#add for hwjpeg"): sin esto el
# APS busca un servicio de JPEG por hardware que no existe en la ROM (init:-1).
vendor.camera.algo.jpeghwencode=0
EOF

{
  echo "# La cámara corre como untrusted_app (no como app de sistema de OxygenOS)."
  echo "# 1) leer y cargar librerías de /odm y /vendor (vendor_file) a través del namespace sphal"
  echo "# 2) hablar con el DSP (fastrpc: /dev/adsprpc-*) para los algoritmos de captura"
  for d in untrusted_app untrusted_app_34 untrusted_app_32; do
    echo "allow $d vendor_file dir { search getattr open read }"
    echo "allow $d vendor_file file { read open getattr map execute }"
    echo "allow $d adsprpcd_file dir { search getattr open read }"
    echo "allow $d adsprpcd_file file { read open getattr map execute }"
    for t in vendor_xdsp_device vendor_qdsp_device; do
      echo "allow $d $t chr_file { read write open ioctl getattr map }"
      echo "allowxperm $d $t chr_file ioctl 0x0000-0xffff"
    done
  done
} > "$STAGE/sepolicy.rule"

( cd "$STAGE" && zip -r9q "$ZIP" . )
rm -rf "$TMP"

echo
echo "Listo: $ZIP ($(du -h "$ZIP" | cut -f1))"
echo "Contenido: $MAN"
echo "Dependencias: $REPORT"
