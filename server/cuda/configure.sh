#!/bin/sh
set -eu
# In the verified Jellyfin FFmpeg source tree.
sed -i '/extern const AVFilter ff_vf_scale_cuda;/a extern const AVFilter ff_vf_ferelix_cuda;' libavfilter/allfilters.c
echo 'OBJS-$(CONFIG_FERELIX_CUDA_FILTER) += vf_ferelix_cuda.o vf_ferelix_cuda.ptx.o cuda/load_helper.o' >> libavfilter/Makefile
./configure --cc=clang --disable-everything --disable-autodetect --disable-network --disable-doc --disable-debug \
    --disable-ffprobe --disable-ffplay --disable-x86asm --enable-ffmpeg --enable-ffnvcodec \
    --enable-cuda-llvm --enable-nvdec --enable-protocol=file,pipe \
    --enable-hwaccel=h264_nvdec,hevc_nvdec --enable-decoder=h264,hevc \
    --enable-parser=h264,hevc --enable-demuxer=matroska,mov --enable-muxer=null \
    --enable-encoder=wrapped_avframe --enable-filter=scale_cuda,ferelix_cuda,trim,format,null
