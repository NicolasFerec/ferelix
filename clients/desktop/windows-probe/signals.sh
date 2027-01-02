#!/usr/bin/env bash
# Synthetic files only. All audio tracks contain silence.
set -euo pipefail
out=${1:?output directory}
mkdir -p "$out"
out=$(realpath "$out")
FERELIX_TEST_4K=1 bash ../prototype/hdr10.sh "$out/hdr10.mkv"
cd "$out"
encode() { ffmpeg -y -nostdin -loglevel error "$@"; }
encode -f lavfi -i testsrc2=size=1920x1080:rate=24 -f lavfi -i anullsrc=r=48000:cl=stereo -t 10 -c:v libx264 -preset ultrafast -c:a aac baseline.mp4
encode -i baseline.mp4 -t 4 -vf scale=640:360 -c:v libx264 -preset ultrafast -c:a copy h264-aac.mkv
for audio in ac3 eac3 dca truehd flac; do
  encode -i h264-aac.mkv -c:v copy -c:a "$audio" -strict -2 "h264-$audio.mkv"
done
encode -i h264-aac.mkv -c:v libx265 -preset ultrafast -x265-params log-level=error:pools=2 -c:a copy hevc.mkv
encode -i h264-aac.mkv -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -c:a libopus vp9.webm
encode -i h264-aac.mkv -c:v libaom-av1 -cpu-used 8 -threads 2 -c:a copy av1.mp4
sha256sum *.mp4 *.mkv *.webm >SHA256SUMS
