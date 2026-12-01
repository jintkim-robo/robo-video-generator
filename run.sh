#!/bin/bash
# usage: ./run.sh [config.json]   — TTS → render → phone-safe encode
#   config "format": "portrait" (720x1280, default) or "landscape" (1920x1080); RVG_FORMAT=landscape overrides it
set -e
PY=${PYTHON:-python3}
export PYTHONUTF8=1  # Windows の既定(cp932)ではなく UTF-8 で読み書きする
# PYTHON がパスなら、cd する前の場所を基準に絶対パスにする（空白を含むパスも可）
case $PY in
  */*)
    # Windows の venv は bin/ ではなく Scripts/ にできる
    if [ ! -x "$PY" ] && [ -x "${PY%bin/python}Scripts/python.exe" ]; then PY="${PY%bin/python}Scripts/python.exe"; fi
    case $PY in /*|?:*) ;; *) PY="$PWD/$PY";; esac
    PYCMD=("$PY");;
  *) PYCMD=($PY);;
esac
cd "$(dirname "$0")"
export RVG_CONFIG=${1:-${RVG_CONFIG:-config.json}}
OUT=$("${PYCMD[@]}" -c "import json,os;print(json.load(open(os.environ['RVG_CONFIG']))['out'])")
CFMT=$("${PYCMD[@]}" -c "import json,os;print(json.load(open(os.environ['RVG_CONFIG'])).get('format','portrait'))" | tr A-Z a-z)
FMT=$(echo "${RVG_FORMAT:-$CFMT}" | tr A-Z a-z)
case "$FMT" in portrait|landscape) ;; *) echo "format must be portrait or landscape, got: $FMT" >&2; exit 1;; esac
# RVG_FORMAT different from the config's format: keep both videos (out/video.mp4 and out/video-landscape.mp4)
[ "$FMT" != "$CFMT" ] && OUT="${OUT%.*}-$FMT.${OUT##*.}"
mkdir -p "$(dirname "$OUT")" build
SCRIPT=$("${PYCMD[@]}" -c "import json,os;print(json.load(open(os.environ['RVG_CONFIG'])).get('script','script.json'))")
cp "$SCRIPT" build/script.json
(cd build && RVG_CONFIG="../$RVG_CONFIG" "${PYCMD[@]}" ../tts.py && RVG_CONFIG="../$RVG_CONFIG" "${PYCMD[@]}" ../render.py)
# H.264 Main / yuv420p / AAC / faststart = plays on iOS/Android/LINE/Slack. 720x1280 fits level 3.1; 1920x1080 needs 4.0
LEVEL=3.1; [ "$FMT" = landscape ] && LEVEL=4.0
ffmpeg -y -loglevel error -i build/video.mp4 -i build/audio.m4a -c:v libx264 -profile:v main -level $LEVEL -crf 21 -pix_fmt yuv420p -c:a aac -b:a 128k -shortest -movflags +faststart "$OUT"
ffmpeg -y -loglevel error -ss 3 -i "$OUT" -frames:v 1 "${OUT%.*}-frame.png"
echo "done: $OUT"
