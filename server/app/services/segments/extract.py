"""Cancellable background FFmpeg invocations. Media never leaves this process tree."""

import asyncio
import json
import math
import os
from contextlib import suppress
from pathlib import Path

from app.services import background_process
from app.services.scan_workers import BACKGROUND_PREFIX


async def ffmpeg(args: list[str], *, diagnostics: list[bytes] | None = None) -> bytes:
    return await _run(
        [
            os.getenv("FERELIX_FFMPEG_PATH", "ffmpeg"),
            "-nostdin",
            "-loglevel",
            "error" if diagnostics is None else "info",
            "-threads",
            "2",
            "-filter_threads",
            "1",
            *args,
        ],
        diagnostics,
    )


async def probe(path: str, *args: str) -> dict:
    executable = Path(os.getenv("FERELIX_FFMPEG_PATH", "ffmpeg"))
    program = executable.with_name("ffprobe" + executable.suffix)
    try:
        return json.loads(
            await _run([
                os.getenv("FERELIX_FFPROBE_PATH", str(program)),
                "-v",
                "error",
                "-select_streams",
                "V:0",
                *args,
                "-of",
                "json",
                path,
            ])
        )
    except OSError, RuntimeError, ValueError, TimeoutError:
        # Metadata is a hint. Keep the existing content-based detector available.
        return {}


async def _run(args: list[str], diagnostics: list[bytes] | None = None) -> bytes:
    proc = await background_process.spawn(
        *BACKGROUND_PREFIX,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL if diagnostics is None else asyncio.subprocess.PIPE,
    )
    try:
        async with asyncio.timeout(240):
            data, messages = await proc.communicate()
            if diagnostics is not None and messages:
                diagnostics.append(messages)
        if proc.returncode:
            raise RuntimeError(f"FFmpeg {proc.returncode}: {'Chromaprint' if 'chromaprint' in args else 'video'}")
        return data
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.communicate()


async def video_end(path: str, duration: float) -> float:
    # Packet PTS uses the original time base, whereas input -ss is relative
    # to the start of the container. Never extend beyond the playback duration.
    # Some containers include minutes of audio/subtitles after the last
    # video packet. A near-EOF seek can land beyond the entire video track.
    for window in (15, 300):
        metadata = await probe(
            path,
            "-read_intervals",
            f"{max(0, duration - window)}%",
            "-show_entries",
            "format=start_time:packet=pts_time,duration_time",
        )
        if not metadata:
            break
        try:
            start = float(metadata.get("format", {}).get("start_time", 0))
            last = (
                max(
                    float(p["pts_time"]) + float(p.get("duration_time", 0))
                    for p in metadata.get("packets", [])
                    if "pts_time" in p
                )
                - start
            )
        except ValueError, TypeError:
            continue
        if math.isfinite(last) and max(0, duration - 300) < last:
            return min(duration, last)
    return duration
