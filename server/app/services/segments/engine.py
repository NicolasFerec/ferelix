"""Production detectors. Compare openings by season and classify endings independently."""

import asyncio
import json
import math
import os
import signal
import sys
import tempfile
from contextlib import suppress
from pathlib import Path

from app.models import MediaFile
from app.models.segments import MediaSegment
from app.services.scan_workers import BACKGROUND_PREFIX
from app.services.transcoding.hardware import HardwareDevice

from .extract import ffmpeg
from .skipper14.engine import Result
from .skipper14.engine import analyze as analyze_openings

__all__ = ["Result", "analyze", "chromaprint_available"]


async def chromaprint_available() -> bool:
    try:
        return b"fp_format" in await ffmpeg(["-h", "muxer=chromaprint"])
    except OSError, RuntimeError, TimeoutError:
        return False


async def _ending(file: MediaFile, film: bool, device: HardwareDevice | None) -> Result:
    duration = file.duration
    if not duration or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid duration")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", TMPDIR=tmp, TEMP=tmp, TMP=tmp)
        if device:
            vendors = {"nvidia": "nvidia", "amf": "amd", "qsv": "intel"}
            env["FERELIX_ANALYSIS_VENDOR"] = vendors.get(device.type, "gpu")
            if device.type == "vaapi" and device.path:
                env["FERELIX_ANALYSIS_RENDER_NODE"] = device.path
        if device and device.type == "nvidia" and device.index is not None:
            env["CUDA_VISIBLE_DEVICES"] = str(device.index)
        proc = await asyncio.create_subprocess_exec(
            *BACKGROUND_PREFIX,
            sys.executable,
            "-m",
            "app.services.segments.credits.worker",
            str(await asyncio.to_thread(Path(file.file_path).resolve)),
            str(duration),
            "film" if film else "episode",
            device.type if device else "cpu",
            cwd=Path(__file__).parents[3],
            env=env,
            start_new_session=os.name == "posix",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(600):
                output, _ = await proc.communicate()
        finally:
            if proc.returncode is None:
                with suppress(ProcessLookupError):
                    if os.name == "posix":
                        os.killpg(proc.pid, signal.SIGKILL)
                    else:
                        killer = await asyncio.create_subprocess_exec("taskkill", "/F", "/T", "/PID", str(proc.pid))
                        await killer.wait()
                await proc.communicate()
        if proc.returncode:
            raise RuntimeError("End credits analysis failed")
    segments = []
    previous = 0
    for start, end in json.loads(output):
        a, b = round(start * 1000), round(end * 1000)
        if not previous <= a < b <= round(duration * 1000):
            raise ValueError("Invalid interval")
        segments.append(MediaSegment(kind="credits", start_ms=a, end_ms=b, automatic=True))
        previous = b
    return Result(segments)


async def analyze(
    files: list[MediaFile],
    kind: str,
    season: str,
    device: HardwareDevice | None,
    episodes: dict[int, int] | None = None,
) -> dict[int, Result]:
    if kind == "intro":
        results = await analyze_openings(files, kind, season, device, episodes)
        for result in results.values():
            for segment in result.segments:
                segment.automatic = True
        return results
    if not files or kind != "credits":
        raise ValueError("Invalid group")
    results = {}
    for file in files:
        try:
            results[file.id] = await _ending(file, not season, device)
        except (ValueError, RuntimeError, OSError, TimeoutError, OverflowError, TypeError) as exc:
            results[file.id] = Result([], f"Credits analysis failed ({type(exc).__name__})")
    return results
