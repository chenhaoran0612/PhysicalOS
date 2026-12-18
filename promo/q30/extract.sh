#!/bin/bash
# Seedance clips -> 30 fps JPEG frames the edit page reads (out/q30/clips/<name>/0001.jpg ...).
cd "$(dirname "$0")/.." || exit 2
for clip in out/q30/seedance/*.mp4; do
  name=$(basename "$clip" .mp4); dir=out/q30/clips/$name
  [ -f "$dir/0001.jpg" ] && continue
  mkdir -p "$dir" && ffmpeg -hide_banner -loglevel error -y -i "$clip" -vf "fps=30,scale=1920:1080" -q:v 2 "$dir/%04d.jpg"
  echo "$name $(ls "$dir" | wc -l) frames"
done
