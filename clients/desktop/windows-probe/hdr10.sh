#!/usr/bin/env bash
# Synthetic, silent Main 10 test signal. Do not rely on container tags alone.
set -eu
size=640x360
if [[ ${FERELIX_TEST_4K:-0} == 1 ]]; then size=3840x2160; fi
ffmpeg -nostdin -loglevel error -n -f lavfi -i "testsrc2=size=$size:rate=24" -f lavfi -i anullsrc \
  -t 15 -pix_fmt yuv420p10le -c:v libx265 -preset ultrafast \
  -x265-params 'log-level=error:pools=2:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc:hdr10=1:max-cll=1000,400:master-display=G(13250,34500)B(7500,3000)R(34000,16000)WP(15635,16450)L(10000000,1)' \
  -c:a aac "${1:?pass an unused .mkv path}"
