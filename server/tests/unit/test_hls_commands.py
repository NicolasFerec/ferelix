"""Tests for FFmpeg HLS command construction."""

import pytest

from app.services.transcoding.commands import HlsCommandBuilder, HlsCommandOptions
from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice
from app.services.transcoding.hdr import hdr_candidates


def test_vaapi_transcode_uses_hardware_decode_when_source_codec_is_supported() -> None:
    hw_accel = HardwareAcceleration(selected_device="auto")
    hw_accel.devices = [
        HardwareDevice(
            id="vaapi:/dev/dri/renderD128",
            type="vaapi",
            name="VAAPI renderD128",
            path="/dev/dri/renderD128",
            encoders={"h264": "h264_vaapi"},
            decoders={"hevc"},
        )
    ]
    hw_accel._detected = True

    cmd = HlsCommandBuilder("ffmpeg", hw_accel).build_transcode(
        HlsCommandOptions(
            input_path="/media/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/segment_%03d.ts",
            source_video_codec="h265",
            video_codec="h264",
        )
    )

    assert cmd[cmd.index("-vaapi_device") + 1] == "/dev/dri/renderD128"
    assert cmd[cmd.index("-hwaccel") + 1] == "vaapi"
    assert cmd[cmd.index("-hwaccel_output_format") + 1] == "vaapi"
    assert cmd[cmd.index("-c:v") + 1] == "h264_vaapi"
    assert cmd[cmd.index("-map_metadata") + 1] == "-1"
    assert cmd[cmd.index("-map_chapters") + 1] == "-1"
    assert cmd[cmd.index("-avoid_negative_ts") + 1] == "disabled"
    assert cmd[cmd.index("-max_delay") + 1] == "5000000"
    assert cmd[cmd.index("-vf") + 1] == "scale_vaapi=format=nv12"
    assert "-g:v:0" not in cmd
    assert "-keyint_min:v:0" not in cmd
    assert "hwupload" not in cmd


def test_vaapi_transcode_keeps_software_decode_when_burning_subtitles() -> None:
    hw_accel = HardwareAcceleration(selected_device="auto")
    hw_accel.devices = [
        HardwareDevice(
            id="vaapi:/dev/dri/renderD128",
            type="vaapi",
            name="VAAPI renderD128",
            path="/dev/dri/renderD128",
            encoders={"h264": "h264_vaapi"},
            decoders={"hevc"},
        )
    ]
    hw_accel._detected = True

    cmd = HlsCommandBuilder("ffmpeg", hw_accel).build_transcode(
        HlsCommandOptions(
            input_path="/media/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/segment_%03d.ts",
            source_video_codec="hevc",
            video_codec="h264",
            subtitle_stream_index=2,
        )
    )

    assert "-hwaccel" not in cmd
    assert "subtitles=filename=/media/movie.mkv:stream_index=0,format=nv12,hwupload" in cmd


def test_bitmap_subtitles_are_composited_before_resizing_and_vaapi_upload() -> None:
    hardware = HardwareAcceleration(selected_device="auto")
    hardware.devices = [
        HardwareDevice(
            id="vaapi:/dev/dri/renderD128",
            type="vaapi",
            name="VAAPI",
            path="/dev/dri/renderD128",
            encoders={"h264": "h264_vaapi"},
        )
    ]
    hardware._detected = True
    command = HlsCommandBuilder("ffmpeg", hardware).build_transcode(
        HlsCommandOptions(
            input_path="/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/segment_%03d.ts",
            subtitle_stream_index=2,
            is_image_subtitle=True,
            max_width=640,
            max_height=360,
        )
    )
    graph = command[command.index("-filter_complex") + 1]
    assert graph.startswith("[0:V:0][0:2]overlay,scale=w='max(2,trunc(iw*sar*")
    assert "640/(iw*sar)" in graph and "360/ih" in graph
    assert "setsar=1" in graph
    assert graph.endswith(",format=nv12,hwupload[vout]")


def test_nvidia_transcode_uses_cuda_decode_without_scaling() -> None:
    hw_accel = HardwareAcceleration(selected_device="auto")
    hw_accel.devices = [
        HardwareDevice(
            id="nvidia:0",
            type="nvidia",
            name="NVIDIA GPU",
            index=0,
            encoders={"h264": "h264_nvenc"},
            decoders={"hevc"},
        )
    ]
    hw_accel._detected = True

    cmd = HlsCommandBuilder("ffmpeg", hw_accel).build_transcode(
        HlsCommandOptions(
            input_path="/media/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/segment_%03d.ts",
            source_video_codec="hevc",
            video_codec="h264",
            real_frame_rate=23.976,
        )
    )

    assert cmd[cmd.index("-hwaccel") + 1] == "cuda"
    assert cmd[cmd.index("-hwaccel_output_format") + 1] == "cuda"
    assert cmd[cmd.index("-hwaccel_device") + 1] == "0"
    assert cmd[cmd.index("-c:v") + 1] == "h264_nvenc"
    assert cmd[cmd.index("-pix_fmt") + 1] == "cuda"
    assert cmd[cmd.index("-vf") + 1] == "scale_cuda=format=yuv420p"
    assert cmd[cmd.index("-g:v:0") + 1] == "144"
    assert cmd[cmd.index("-keyint_min:v:0") + 1] == "144"
    assert "-force_key_frames" not in cmd
    assert cmd[cmd.index("-rc") + 1] == "vbr"
    assert cmd[cmd.index("-cq") + 1] == "19"
    assert cmd[cmd.index("-b:v") + 1] == "0"
    assert cmd[cmd.index("-tune") + 1] == "hq"


@pytest.mark.parametrize("bitrate", [5000000, 40000000])
def test_explicit_nvenc_bitrate_overrides_automatic_quality(bitrate: int) -> None:
    hardware = HardwareAcceleration(selected_device="auto")
    hardware.devices = [HardwareDevice(id="nvidia:0", type="nvidia", name="GPU", encoders={"h264": "h264_nvenc"})]
    hardware._detected = True
    command = HlsCommandBuilder("ffmpeg", hardware).build_transcode(
        HlsCommandOptions(
            input_path="/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/%03d.ts",
            video_bitrate=bitrate,
        )
    )
    assert command[command.index("-b:v") + 1] == str(bitrate)
    assert command[command.index("-maxrate") + 1] == str(int(bitrate * 1.2))
    assert "-cq" not in command


def test_nvidia_transcode_uses_cuda_decode_when_scaling() -> None:
    hw_accel = HardwareAcceleration(selected_device="auto")
    hw_accel.devices = [
        HardwareDevice(
            id="nvidia:0",
            type="nvidia",
            name="NVIDIA GPU",
            index=0,
            encoders={"h264": "h264_nvenc"},
            decoders={"hevc"},
        )
    ]
    hw_accel._detected = True

    cmd = HlsCommandBuilder("ffmpeg", hw_accel).build_transcode(
        HlsCommandOptions(
            input_path="/media/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/segment_%03d.ts",
            source_video_codec="hevc",
            video_codec="h264",
            max_width=1280,
            max_height=720,
        )
    )

    assert cmd[cmd.index("-hwaccel") + 1] == "cuda"
    vf = cmd[cmd.index("-vf") + 1]
    assert vf.startswith("scale_cuda=")
    assert vf.endswith(":format=yuv420p,setsar=1")
    assert cmd[cmd.index("-pix_fmt") + 1] == "cuda"


@pytest.mark.parametrize("height", [1080, None])
@pytest.mark.parametrize("supported,pixel_format", [(True, "yuv420p10le"), (False, "yuv420p10le"), (True, "yuv420p")])
def test_nvidia_hdr_pipeline(height, supported, pixel_format):
    hardware = HardwareAcceleration(selected_device="auto")
    hardware.devices = [
        HardwareDevice(
            id="nvidia:0",
            type="nvidia",
            name="GPU",
            encoders={"h264": "h264_nvenc"},
            decoders={"hevc"},
            hdr={("hevc", "smpte2084"): list(hdr_candidates("nvidia", "smpte2084", None, 0))[1]} if supported else {},
        )
    ]
    hardware._detected = True
    cmd = HlsCommandBuilder("ffmpeg", hardware).build_transcode(
        HlsCommandOptions(
            input_path="/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/%03d.ts",
            source_video_codec="hevc",
            source_color_transfer="smpte2084",
            source_pixel_format=pixel_format,
            max_height=height,
        )
    )
    vf = cmd[cmd.index("-vf") + 1]
    assert cmd[cmd.index("-color_trc") + 1] == "bt709"
    if not supported or pixel_format == "yuv420p":
        assert "-init_hw_device" not in cmd
        assert "zscale=" in vf
        return
    assert cmd.index("-init_hw_device") < cmd.index("-i")
    assert cmd[cmd.index("-hwaccel") + 1] == "cuda"
    assert cmd[cmd.index("-pix_fmt") + 1] == "nv12"
    assert (
        "hwdownload,format=p010le,setparams=color_primaries=bt2020:color_trc=smpte2084:colorspace=bt2020nc,hwupload,tonemap_opencl="
        in vf
    )
    assert vf.endswith("hwdownload,format=nv12")
    assert "zscale" not in vf
    if height:
        assert vf.startswith("scale_cuda=")
        assert ":format=p010le,setsar=1,hwdownload" in vf
    else:
        assert vf.startswith("hwdownload")


@pytest.mark.parametrize("transfer", ["smpte2084", "arib-std-b67"])
def test_hdr_is_tonemapped_before_nvenc_encoding(transfer: str) -> None:
    hardware = HardwareAcceleration(selected_device="auto")
    hardware.devices = [
        HardwareDevice(id="nvidia:0", type="nvidia", name="GPU", encoders={"h264": "h264_nvenc"}, decoders={"hevc"})
    ]
    hardware._detected = True
    command = HlsCommandBuilder("ffmpeg", hardware).build_transcode(
        HlsCommandOptions(
            input_path="/hdr.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/%03d.ts",
            source_video_codec="hevc",
            source_color_transfer=transfer,
        )
    )
    assert "-hwaccel" not in command
    assert command[command.index("-c:v") + 1] == "h264_nvenc"
    assert "tonemap=tonemap=mobius" in command[command.index("-vf") + 1]
    assert command[command.index("-color_trc") + 1] == "bt709"


def test_video_copy_preserves_hdr_without_tonemapping() -> None:
    hardware = HardwareAcceleration(selected_device="software")
    hardware._detected = True
    command = HlsCommandBuilder("ffmpeg", hardware).build_transcode(
        HlsCommandOptions(
            input_path="/hdr.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/%03d.ts",
            video_codec="copy",
            source_color_transfer="smpte2084",
        )
    )
    assert "-vf" not in command
    assert "-color_trc" not in command


def test_fmp4_hls_uses_fragment_discontinuity_segment_option() -> None:
    hw_accel = HardwareAcceleration(selected_device="software")
    hw_accel._detected = True

    cmd = HlsCommandBuilder("ffmpeg", hw_accel).build_transcode(
        HlsCommandOptions(
            input_path="/media/movie.mkv",
            playlist_path="/tmp/playlist.m3u8",
            segment_pattern="/tmp/segment_%03d.m4s",
            source_video_codec="hevc",
            video_codec="copy",
            hls_segment_type="fmp4",
        )
    )

    assert cmd[cmd.index("-hls_segment_type") + 1] == "fmp4"
    assert cmd[cmd.index("-hls_fmp4_init_filename") + 1] == "init.mp4"
    assert cmd[cmd.index("-hls_segment_options") + 1] == "movflags=+frag_discont"


def test_remux_selects_requested_video_and_normalizes_hevc_codec_tag():
    hardware = HardwareAcceleration(selected_device="software")
    hardware._detected = True
    command = HlsCommandBuilder("ffmpeg", hardware).build_remux(
        input_path="movie.mkv",
        playlist_path="playlist.m3u8",
        segment_pattern="%03d.m4s",
        video_stream_index=2,
        audio_stream_index=3,
        source_video_codec="hevc",
        hls_segment_type="fmp4",
    )
    maps = [command[index + 1] for index, option in enumerate(command) if option == "-map"]
    assert maps == ["0:2", "0:3"]
    assert command[command.index("-tag:v") + 1] == "hvc1"


def test_fmp4_hevc_to_h264_does_not_inherit_source_tag() -> None:
    hardware = HardwareAcceleration(selected_device="software")
    hardware._detected = True
    command = HlsCommandBuilder("ffmpeg", hardware).build_transcode(
        HlsCommandOptions(
            input_path="movie.mkv",
            playlist_path="index.m3u8",
            segment_pattern="%d.m4s",
            source_video_codec="hevc",
            video_codec="h264",
            hls_segment_type="fmp4",
        )
    )
    assert "hvc1" not in command
    assert "0:V:0" in command


def test_auto_skips_incompatible_first_gpu_and_never_initializes_it_for_software() -> None:
    hardware = HardwareAcceleration(selected_device="auto")
    hardware._detected = True
    hardware.devices = [
        HardwareDevice(id="first", type="vaapi", name="A", path="/dev/dri/renderD128", encoders={"av1": "av1_vaapi"}),
        HardwareDevice(id="second", type="nvidia", name="B", index=1, encoders={"h264": "h264_nvenc"}),
    ]
    options = HlsCommandOptions(input_path="movie.mkv", playlist_path="index.m3u8", segment_pattern="%d.ts")
    builder = HlsCommandBuilder("ffmpeg", hardware)
    command = builder.build_transcode(options)
    assert "h264_nvenc" in command
    assert command[command.index("-gpu") + 1] == "1"
    assert "-vaapi_device" not in command
    hardware.set_selected_device("first")
    command = builder.build_transcode(options)
    assert "libx264" in command
    assert "-vaapi_device" not in command


@pytest.mark.parametrize("transfer", ["smpte2084", "arib-std-b67"])
@pytest.mark.parametrize("height", [None, 720])
@pytest.mark.parametrize(
    "backend,route,filter_name",
    [
        ("nvidia", "cuda", "tonemap_cuda=tonemap=reinhard"),
        ("vaapi", "vaapi-vulkan", "libplacebo=format=bgra:tonemapping=reinhard"),
        ("vaapi", "vaapi-opencl", "tonemap_opencl"),
        ("qsv", "qsv-opencl", "tonemap_opencl"),
    ],
)
def test_auto_hdr_uses_best_tested_device_and_honors_manual_selection(transfer, height, backend, route, filter_name):
    hardware = HardwareAcceleration(selected_device="auto")
    path = "/dev/dri/renderD129"
    encoder = {"qsv": "h264_qsv", "vaapi": "h264_vaapi", "nvidia": "h264_nvenc"}[backend]
    pipeline = next(p for p in hdr_candidates(backend, transfer, path, 1) if p.name == route)
    hardware.devices = [
        HardwareDevice(
            id="first",
            type="nvidia",
            name="A",
            index=0,
            encoders={"h264": "h264_nvenc"},
            decoders={"hevc"},
            hdr={("hevc", transfer): list(hdr_candidates("nvidia", transfer, None, 0))[-1]},
        ),
        HardwareDevice(
            id="second",
            type=backend,
            name="B",
            index=1,
            path=path,
            encoders={"h264": encoder},
            decoders={"hevc"},
            hdr={("hevc", transfer): pipeline},
        ),
    ]
    hardware._detected = True
    builder = HlsCommandBuilder("ffmpeg", hardware)
    options = HlsCommandOptions(
        "input.mkv",
        "test.m3u8",
        "%03d.ts",
        source_video_codec="hevc",
        source_pixel_format="yuv420p10le",
        source_color_transfer=transfer,
        max_height=height,
    )
    cmd = builder.build_transcode(options)
    vf = cmd[cmd.index("-vf") + 1]
    assert cmd[cmd.index("-c:v") + 1] == encoder
    assert filter_name in vf and "hwdownload" not in vf and "zscale" not in vf
    assert f"color_trc={transfer}" in vf
    assert (":format=p010le,setsar=1" in vf) == bool(height)
    assert cmd[cmd.index("-color_trc") + 1] == "bt709"
    if backend == "vaapi":
        assert any(path in arg for arg in cmd)
        assert "-vaapi_device" not in cmd
    hardware.set_selected_device("first")
    fallback = builder.build_transcode(options)
    assert "hwdownload,format=p010le,zscale" in fallback[fallback.index("-vf") + 1]
    hardware.set_selected_device("software")
    assert "-hwaccel" not in builder.build_transcode(options)
    options.video_codec = "copy"
    hardware.set_selected_device("auto")
    assert "-vf" not in builder.build_transcode(options)


def test_quick_sync_resizes_sdr_on_device():
    hardware = HardwareAcceleration(selected_device="auto")
    hardware.devices = [
        HardwareDevice(id="qsv:auto", type="qsv", name="Intel", encoders={"h264": "h264_qsv"}, decoders={"hevc"})
    ]
    hardware._detected = True
    cmd = HlsCommandBuilder("ffmpeg", hardware).build_transcode(
        HlsCommandOptions("movie", "list", "seg", source_video_codec="hevc", max_height=720)
    )
    assert cmd[cmd.index("-hwaccel") + 1] == "qsv"
    assert cmd[cmd.index("-vf") + 1].startswith("scale_qsv=")
    assert cmd[cmd.index("-pix_fmt") + 1] == "qsv"


@pytest.mark.parametrize("bitmap", [False, True])
def test_vaapi_burn_in_keeps_subtitles_out_of_hdr_conversion(bitmap):
    hw = HardwareAcceleration(selected_device="auto")
    hw.devices = [HardwareDevice("va", "vaapi", "GPU", path="/dev/dri/renderD128", encoders={"h264": "h264_vaapi"})]
    hw._detected = True
    cmd = HlsCommandBuilder("ffmpeg", hw).build_transcode(
        HlsCommandOptions(
            "movie.mkv",
            "list",
            "pattern",
            source_color_transfer="smpte2084",
            max_height=720,
            subtitle_stream_index=3,
            is_image_subtitle=bitmap,
        )
    )
    graph = cmd[cmd.index("-filter_complex" if bitmap else "-vf") + 1]
    assert graph.index("tonemap=") < graph.index("overlay" if bitmap else "subtitles=") < graph.index("hwupload")
    if bitmap:
        assert "[sdr];[sdr][0:3]overlay,scale=" in graph
