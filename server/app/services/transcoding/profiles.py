"""Small SDR decode/filter/encode matrix. Generate each input once for all boards."""

import json
import logging
import subprocess
import tempfile
from pathlib import Path

from app.services.transcoding.commands import HlsCommandOptions
from app.services.transcoding.hdr import HDR_SAMPLES
from app.services.transcoding.scheduling import Choice, Scheduler

logger = logging.getLogger(__name__)


def run(cmd: list[str]) -> bytes:
    return subprocess.run(cmd, check=True, timeout=12, capture_output=True).stdout


def probe_profiles(scheduler: Scheduler) -> None:
    hardware = scheduler.hardware
    ffmpeg = hardware.ffmpeg_path
    probe = Path(ffmpeg).with_name("ffprobe.exe" if Path(ffmpeg).suffix.lower() == ".exe" else "ffprobe")
    verified = {}
    with tempfile.TemporaryDirectory(prefix="ferelix-sdr-") as directory:
        for codec, depth in (("h264", 8), ("hevc", 8), ("hevc", 10), ("av1", 10), ("vp9", 10)):
            devices = [d for d in hardware.devices if codec in d.decoders and "h264" in d.encoders]
            if not devices:
                continue
            sample = Path(directory) / "sample.mkv"
            pixel = "yuv420p10le" if depth == 10 else "yuv420p"
            encoder = HDR_SAMPLES.get(codec, ("libx264", "-preset", "veryfast"))
            extra = ["-x265-params", "pools=2"] if codec == "hevc" else []
            try:
                run([
                    ffmpeg,
                    "-v",
                    "error",
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "color=size=3840x2160:rate=24",
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    pixel,
                    "-threads",
                    "2",
                    "-c:v",
                    *encoder,
                    *extra,
                    str(sample),
                ])
                metadata = json.loads(
                    run([
                        str(probe) if probe.exists() else "ffprobe",
                        "-v",
                        "error",
                        "-show_entries",
                        "stream=profile,pix_fmt",
                        "-of",
                        "json",
                        str(sample),
                    ])
                )["streams"][0]
                if metadata["pix_fmt"] != pixel:
                    continue
                profile = metadata["profile"]
            except OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError:
                logger.debug("Profile sample unavailable for %s/%s", codec, depth, exc_info=True)
                continue
            o = HlsCommandOptions(
                str(sample),
                "",
                "",
                source_video_codec=codec,
                source_pixel_format=pixel,
                depth=depth,
                profile=profile,
                width=3840,
                height=2160,
                max_height=1080,
                real_frame_rate=24,
            )
            for device in devices:
                cmd = scheduler.command(Choice(device, 4), o)
                if "-hwaccel" not in cmd or "-vf" not in cmd:
                    continue
                # A hardware-only scaler rejects a silent software decoder fallback.
                args = [*cmd[: cmd.index("-copyts")], "-frames:v", "1", "-f", "null", "-"]
                key = (device.id, codec, profile, depth)
                try:
                    run(args)
                    verified[key] = cmd[cmd.index("-vf") + 1].split("=")[0]
                except OSError, subprocess.SubprocessError:
                    logger.debug("4K scale probe failed for %s", key, exc_info=True)
                    verified[key] = ""
    scheduler.profiles = verified
