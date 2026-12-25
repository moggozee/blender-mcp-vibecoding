#!/bin/bash
# Daily autopilot (macOS / Linux): open the prebuilt villa, let todays_scene.py pick today's look, render, encode.
# Edit the three paths below once, then test it by hand:  bash autopilot/run_daily.sh
# CONNECT AI LAB
set -euo pipefail

PKG="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
BLENDER="$(command -v "$BLENDER" || command -v blender || true)"
SCENE="${SCENE:-$PKG/scenes/blend/golden-hour-villa.blend}"
OUT="${OUT:-$PKG/out}"
WATERMARK="${WATERMARK:-$PKG/docs/media/cal_watermark.png}"   # set WATERMARK= to skip
LOCK="${TMPDIR:-/tmp}/blender_mcp_vibecoding.lock"
DAY="$(date +%F)"

if [ ! -x "$BLENDER" ]; then echo "Blender not found. Set BLENDER=/path/to/blender and run again."; exit 1; fi
if [ ! -f "$SCENE" ]; then echo "Scene not found: $SCENE. Download it first: uv run tools/get_scene.py golden-hour-villa"; exit 1; fi
# a lock older than a day was left by a crash or a power cut
if [ -e "$LOCK" ] && [ -z "$(find "$LOCK" -mmin +1440)" ]; then echo "GPU busy ($LOCK). Try again later."; exit 0; fi
echo "autopilot $$ $(date '+%F %T')" > "$LOCK"
trap 'rm -f "$LOCK"' EXIT

mkdir -p "$OUT/$DAY"
start=$(date +%s)
"$BLENDER" -b --disable-autoexec --python-exit-code 1 "$SCENE" -P "$PKG/autopilot/todays_scene.py" -- --out "$OUT" --date "$DAY" "$@" \
  > "$OUT/$DAY/blender.log" 2>&1 || { echo "Blender stopped. The end of $OUT/$DAY/blender.log:"; tail -n 15 "$OUT/$DAY/blender.log"; exit 1; }
echo "render: $(( $(date +%s) - start )) s" | tee -a "$OUT/$DAY/blender.log"

if command -v ffmpeg >/dev/null 2>&1; then
  # only this run's frames: an earlier run today may have left another shot in the same folder
  read -r first last < <(tr -d '\n' < "$OUT/$DAY/params.json" | sed -E 's/.*"frames": *\[ *([0-9]+), *([0-9]+).*/\1 \2/'; echo)
  count=$(( last - first + 1 ))
  if [ -n "$WATERMARK" ] && [ -f "$WATERMARK" ]; then
    # brand corner mark: bottom-right, about 65 % opacity, 100 px tall
    ffmpeg -v error -y -framerate 24 -start_number "$first" -i "$OUT/$DAY/frames/f_%04d.png" -i "$WATERMARK" \
      -filter_complex "[1]scale=-1:100,format=rgba,colorchannelmixer=aa=0.65[w];[0][w]overlay=W-w-40:H-h-40" \
      -frames:v "$count" -c:v libx264 -crf 18 -pix_fmt yuv420p "$OUT/$DAY/todays_scene_$DAY.mp4"
  else
    ffmpeg -v error -y -framerate 24 -start_number "$first" -i "$OUT/$DAY/frames/f_%04d.png" \
      -frames:v "$count" -c:v libx264 -crf 18 -pix_fmt yuv420p "$OUT/$DAY/todays_scene_$DAY.mp4"
  fi
  echo "video: $OUT/$DAY/todays_scene_$DAY.mp4"
else
  echo "ffmpeg not found: frames are in $OUT/$DAY/frames"
fi
