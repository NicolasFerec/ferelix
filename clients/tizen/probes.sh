#!/usr/bin/env bash
# Regenerate the silent MP4 samples used by AVPlay.prepareAsync. No network or media files required.
set -eu
cd "$(dirname "$0")"
mkdir -p public/probes
for size in 1920x1080 3840x2160; do
    for codec in av1 hevc h264; do
        case "$codec" in
            av1) flags=(-c:v libaom-av1 -cpu-used 8 -threads 4 -row-mt 1 -tiles 2x2);;
            hevc) flags=(-c:v libx265 -preset ultrafast -x265-params pools=4:log-level=error -tag:v hvc1);;
            h264) flags=(-c:v libx264 -preset ultrafast -threads 4);;
        esac
        for depth in 8 10; do
            format=yuv420p
            if [[ "$depth" = 10 ]]; then
                [[ "$codec" != h264 ]] || continue
                format=yuv420p10le
            fi
            ffmpeg -loglevel error -y -f lavfi -i "color=black:s=$size:r=30,format=$format" \
                -frames:v 3 -an "${flags[@]}" -movflags +faststart "public/probes/$codec-$depth-$size.mp4"
        done
    done
done
