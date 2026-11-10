#!/usr/bin/env bash
# apply_hw_zoom.sh — aplica el zoom máximo N al CameraHWConfiguration.config del firmware.
# Uso: ./apply_hw_zoom.sh ENTRADA SALIDA [ZOOM=50]
# No se incluye el fichero del firmware en el repo (es propietario): se parchea el tuyo.
set -Eeuo pipefail
IN="${1:?fichero de entrada}"; OUT="${2:?fichero de salida}"; Z="${3:-50}"
# MaxDigitalZoom: el HAL recorta zoomRatio a este valor; zoom real ≈ MaxDigitalZoom × 1.4167 (medido: 17→~24x, 34→~48x)
MD=$(python3 -c "import math;print(f'{math.ceil($Z/1.4167):.1f}')")
sed -E \
  -e "s/^(    MaxDigitalZoom = )[0-9.]+/\1${MD}/" \
  -e "s/^(    ZoomValueList =      0\.60;         )[0-9.]+/\1${Z}.0/" \
  -e "s/^(    custom\.video\.zoom\.range       = 0\.6;         )[0-9.]+/\1${Z}.0/" \
  -e "s/^(    scaleThresholdRatioRange     = .*5\.1;    5\.1;    )[0-9.]+/\1${Z}.1/" \
  -e "s/^(    PreviewRange     =    4\.1;           )[0-9.]+/\1${Z}.0/" \
  -e "s/^(    Range\[2\]       =    2\.1;          )[0-9.]+/\1${Z}.1/" \
  "$IN" > "$OUT"
diff "$IN" "$OUT" || true
