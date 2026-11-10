#!/usr/bin/env bash
# apply_hw_zoom.sh - set the maximum zoom N in the firmware's CameraHWConfiguration.config.
# Usage: ./apply_hw_zoom.sh INPUT OUTPUT [ZOOM=50]
# The firmware file is proprietary and not shipped in this repo: you patch your own copy.
set -Eeuo pipefail
IN="${1:?input file}"; OUT="${2:?output file}"; Z="${3:-50}"
# MaxDigitalZoom: the HAL declares it as android.scaler.availableMaxDigitalZoom and the zoomRatio range,
# and cameraserver clamps zoomRatio to it. Set it to the target zoom (verified: 34 -> stuck at ~34x,
# 50 -> 50x, 70 -> 70x). Check with: dumpsys media.camera | grep -A1 availableMaxDigitalZoom
MD="${Z}.0"
sed -E \
  -e "s/^(    MaxDigitalZoom = )[0-9.]+/\1${MD}/" \
  -e "s/^(    ZoomValueList =      0\.60;         )[0-9.]+/\1${Z}.0/" \
  -e "s/^(    custom\.video\.zoom\.range       = 0\.6;         )[0-9.]+/\1${Z}.0/" \
  -e "s/^(    scaleThresholdRatioRange     = .*5\.1;    5\.1;    )[0-9.]+/\1${Z}.1/" \
  -e "s/^(    PreviewRange     =    4\.1;           )[0-9.]+/\1${Z}.0/" \
  -e "s/^(    Range\[2\]       =    2\.1;          )[0-9.]+/\1${Z}.1/" \
  "$IN" > "$OUT"
diff "$IN" "$OUT" || true
