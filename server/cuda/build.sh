#!/bin/sh
# Build the standalone statistics executable. Run in an empty build directory.
set -eu
src=$(cd "$(dirname "$0")" && pwd)
dest=$1
mkdir -p "$dest" ffmpeg-source nv-source
curl -fsSL --retry 3 https://codeload.github.com/jellyfin/jellyfin-ffmpeg/tar.gz/refs/tags/v7.1.4-3 -o jellyfin-ffmpeg.tar.gz
curl -fsSL --retry 3 https://codeload.github.com/FFmpeg/nv-codec-headers/tar.gz/refs/tags/n12.2.72.0 -o nv-codec-headers.tar.gz
sha256sum -c <<'HASHES'
38fff90f73b3c4f9c3c7270711411a4ec3cbe63b205d4b4a5525bcc532d3d31f  jellyfin-ffmpeg.tar.gz
dbeaec433d93b850714760282f1d0992b1254fc3b5a6cb7d76fc1340a1e47563  nv-codec-headers.tar.gz
HASHES
tar xf jellyfin-ffmpeg.tar.gz -C ffmpeg-source --strip-components=1
tar xf nv-codec-headers.tar.gz -C nv-source --strip-components=1
make -C nv-source install PREFIX="$PWD/nv"
export PKG_CONFIG_PATH="$PWD/nv/lib/pkgconfig"
cp "$src"/vf_ferelix_cuda.c* ffmpeg-source/libavfilter/
(cd ffmpeg-source && sh "$src/configure.sh" && make -j"$(nproc)" ffmpeg)
ffmpeg-source/ffmpeg -filters 2>&1 | grep -q ferelix_cuda
install -m755 ffmpeg-source/ffmpeg "$dest/ferelix-cuda"
mkdir -p "$dest/cuda-source"
cp jellyfin-ffmpeg.tar.gz nv-codec-headers.tar.gz ffmpeg-source/COPYING.LGPLv2.1 \
    "$src"/*.sh "$src"/vf_ferelix_cuda.c* "$dest/cuda-source/"
