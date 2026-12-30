"""Probe the exact 10-bit HDR to SDR filter graphs used by HLS."""

import logging
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

logger = logging.getLogger(__name__)

HDR_TRANSFERS = ("smpte2084", "arib-std-b67")
HDR_SAMPLES = {
    "hevc": ("libx265", "-preset", "ultrafast"),
    "av1": ("libsvtav1", "-preset", "12", "-svtav1-params", "lp=2"),
    "vp9": ("libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8"),
}
SDR_TAGS = ("-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709")


def software_tonemap(transfer: str) -> str:
    return (
        f"zscale=pin=bt2020:p=bt2020:tin={transfer}:min=bt2020nc:t=linear:npl=100,"
        "format=gbrpf32le,tonemap=tonemap=mobius:desat=0,"
        "zscale=p=bt709:t=bt709:m=bt709:r=tv,format=yuv420p"
    )


@dataclass(frozen=True, slots=True)
class HdrPipeline:
    name: str
    input_args: tuple[str, ...]
    scaler: str
    filters: str
    pixel_format: str
    # Prefer processing on the GPU without a round trip through system memory.
    priority: int = 3

    def video_filter(self, dimensions: str | None) -> str:
        if not dimensions:
            return self.filters
        return f"{self.scaler}={dimensions}:format=p010le,setsar=1,{self.filters}"


def hdr_candidates(backend: str, transfer: str, path: str | None, index: int | None) -> Iterator[HdrPipeline]:
    # Some decoders lose the transfer metadata when creating hardware frames.
    tags = f"setparams=color_primaries=bt2020:color_trc={transfer}:colorspace=bt2020nc,"
    download = "hwdownload,format=p010le,"
    opencl = "tonemap_opencl=tonemap=mobius:desat=0:format=nv12:p=bt709:t=bt709:m=bt709"
    if backend == "nvidia":
        decode = ("-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-hwaccel_device", str(index or 0))
        yield HdrPipeline(
            "cuda",
            decode,
            "scale_cuda",
            tags + "tonemap_cuda=tonemap=reinhard:desat=0:format=nv12:p=bt709:t=bt709:m=bt709",
            "cuda",
        )
        yield HdrPipeline(
            "cuda-opencl",
            (
                "-init_hw_device",
                "opencl=ocl:,device_type=gpu,device_vendor=NVIDIA",
                "-filter_hw_device",
                "ocl",
                *decode,
            ),
            "scale_cuda",
            download + tags + "hwupload," + opencl + ",hwdownload,format=nv12",
            "nv12",
            2,
        )
        yield HdrPipeline("cuda-cpu", decode, "scale_cuda", download + software_tonemap(transfer), "yuv420p", 1)
    elif backend == "vaapi" and path:
        va = ("-init_hw_device", f"vaapi=va:{path}")
        decode = ("-hwaccel", "vaapi", "-hwaccel_device", "va", "-hwaccel_output_format", "vaapi")
        if transfer == "smpte2084":
            yield HdrPipeline(
                "vaapi-vpp",
                va + decode,
                "scale_vaapi",
                tags + "tonemap_vaapi=format=nv12:p=bt709:t=bt709:m=bt709",
                "vaapi",
            )
        # Derive VA-API and Vulkan from the same render node, including on hybrid systems.
        drm = ("-init_hw_device", f"drm=dr:{path}", "-init_hw_device", "vaapi=va@dr")
        vulkan = HdrPipeline(
            "vaapi-vulkan",
            (
                *drm,
                "-init_hw_device",
                "vulkan=vk@dr",
                "-filter_hw_device",
                "vk",
                *decode,
            ),
            "scale_vaapi",
            tags + "hwmap=derive_device=drm,format=drm_prime,"
            "libplacebo=format=bgra:tonemapping=reinhard:peak_detect=0:color_primaries=bt709:"
            "color_trc=bt709:colorspace=bt709:range=pc,"
            "hwmap=derive_device=vaapi,format=vaapi,scale_vaapi=format=nv12:out_range=tv",
            "vaapi",
        )
        yield vulkan
        # Some FFmpeg/libplacebo builds reject an imported Vulkan context.
        # Only allow implicit selection on a single render node, and still
        # require the complete DRM mapping and real encode probe to succeed.
        if list(Path("/dev/dri").glob("renderD*")) == [Path(path)] and not Path("/dev/nvidiactl").exists():
            yield replace(vulkan, name="vaapi-libplacebo", input_args=(*drm, *decode))
        yield HdrPipeline(
            "vaapi-opencl",
            (*va, "-init_hw_device", "opencl=ocl@va", "-filter_hw_device", "ocl", *decode),
            "scale_vaapi",
            tags
            + "hwmap=derive_device=opencl:mode=read,"
            + opencl
            + ",hwmap=derive_device=vaapi:mode=write:reverse=1,format=vaapi",
            "vaapi",
        )
        yield HdrPipeline(
            "vaapi-cpu",
            va + decode,
            "scale_vaapi",
            download + software_tonemap(transfer) + ",format=nv12,hwupload",
            "vaapi",
            1,
        )
    elif backend == "qsv":
        decode = (("-qsv_device", path) if path else ()) + ("-hwaccel", "qsv", "-hwaccel_output_format", "qsv")
        if transfer == "smpte2084":
            yield HdrPipeline(
                "qsv-vaapi",
                decode,
                "scale_qsv",
                tags + "hwmap=derive_device=vaapi,format=vaapi,"
                "tonemap_vaapi=format=nv12:p=bt709:t=bt709:m=bt709,hwmap=derive_device=qsv,format=qsv",
                "qsv",
            )
        yield HdrPipeline(
            "qsv-opencl",
            decode,
            "scale_qsv",
            tags
            + "hwmap=derive_device=opencl:mode=read,"
            + opencl
            + ",hwmap=derive_device=qsv:mode=write:reverse=1,format=qsv",
            "qsv",
        )
        yield HdrPipeline("qsv-cpu", decode, "scale_qsv", download + software_tonemap(transfer), "yuv420p", 1)


def probe_hdr(
    ffmpeg: str,
    backend: str,
    path: str | None,
    index: int | None,
    encoder: str,
    encoder_args: list[str],
    *,
    source: str,
) -> dict[str, HdrPipeline]:
    """Require decoded hardware frames, filtering and non-empty encoded output."""
    base = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin"]
    container = "hevc" if source == "hevc" else "matroska"
    try:
        sample = subprocess.run(
            [
                *base,
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=320x192:d=0.2",
                "-frames:v",
                "3",
                "-pix_fmt",
                "yuv420p10le",
                "-c:v",
                *HDR_SAMPLES[source],
                "-f",
                container,
                "-",
            ],
            capture_output=True,
            timeout=15,
            check=True,
        ).stdout
    except OSError, subprocess.SubprocessError:
        logger.debug("Could not generate HDR probe sample", exc_info=True)
        return {}

    selected = {}
    for transfer in HDR_TRANSFERS:
        for pipeline in hdr_candidates(backend, transfer, path, index):
            cmd = [
                *base,
                *pipeline.input_args,
                "-f",
                container,
                "-i",
                "pipe:0",
                "-vf",
                pipeline.video_filter("w=256:h=144"),
                "-c:v",
                encoder,
                *encoder_args,
                "-pix_fmt",
                pipeline.pixel_format,
                *SDR_TAGS,
                "-f",
                "h264",
                "-",
            ]
            try:
                result = subprocess.run(cmd, input=sample, capture_output=True, timeout=15, check=False)
            except OSError, subprocess.SubprocessError:
                logger.debug("HDR probe failed for %s", pipeline.name, exc_info=True)
                continue
            if result.returncode == 0 and result.stdout:
                selected[transfer] = pipeline
                break
            logger.debug("HDR probe %s (%s) failed: %s", pipeline.name, transfer, result.stderr[-500:])
    return selected
