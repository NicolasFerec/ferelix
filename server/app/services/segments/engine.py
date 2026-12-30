"""Production detectors. Compare openings by season and classify endings independently."""

import asyncio
import json
import logging
import math
import os
import signal
import sys
import tempfile
from contextlib import suppress
from pathlib import Path

from app.models import MediaFile
from app.models.segments import MediaSegment
from app.services import background_process
from app.services.scan_workers import BACKGROUND_PREFIX
from app.services.transcoder import get_transcoder
from app.services.transcoding.hardware import HardwareDevice, normalize_video_codec

from .extract import ffmpeg
from .skipper14.engine import Result
from .skipper14.engine import analyze as analyze_openings

__all__ = ["Result", "analyze", "chromaprint_available"]


async def chromaprint_available() -> bool:
    try:
        return b"fp_format" in await ffmpeg(["-h", "muxer=chromaprint"])
    except OSError, RuntimeError, TimeoutError:
        return False


async def _worker(
    module: str, device: HardwareDevice | None, *args: str, payload: bytes | None = None, timeout: int = 600
):
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", TMPDIR=tmp, TEMP=tmp, TMP=tmp)
        env["FERELIX_INTRO_CUDA"] = "1" if device and device.type == "nvidia" else "0"
        fallback = Path(tmp) / "gpu-fallback"
        env.pop("FERELIX_GPU_FALLBACK", None)
        if device:
            env["FERELIX_GPU_FALLBACK"] = str(fallback)
        env.pop("FERELIX_ANALYSIS_ADAPTER", None)
        env.pop("FERELIX_ANALYSIS_VENDOR", None)
        env.pop("FERELIX_ANALYSIS_RENDER_NODE", None)
        if device:
            env["FERELIX_ANALYSIS_ADAPTER"] = json.dumps(device.adapter)
            vendors = {"nvidia": "nvidia", "amf": "amd", "qsv": "intel"}
            if device.adapter:
                env["FERELIX_ANALYSIS_VENDOR"] = vendors.get(device.type, "gpu")
            if device.type == "vaapi" and device.path:
                env["FERELIX_ANALYSIS_RENDER_NODE"] = device.path
        if device and device.type == "nvidia" and device.index is not None:
            env["CUDA_VISIBLE_DEVICES"] = (
                device.id.removeprefix("nvidia:") if device.id.startswith("nvidia:GPU-") else str(device.index)
            )
        proc = await background_process.spawn(
            *BACKGROUND_PREFIX,
            sys.executable,
            "-m",
            f"app.services.segments.{module}.worker",
            *args,
            stdin=asyncio.subprocess.PIPE if payload is not None else asyncio.subprocess.DEVNULL,
            cwd=Path(__file__).parents[3],
            env=env,
            start_new_session=os.name == "posix",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            async with asyncio.timeout(timeout):
                output, _ = await proc.communicate(payload)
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
            raise RuntimeError("Segment analysis failed")
        result = json.loads(output)
        if device and fallback.exists():
            get_transcoder().scheduler.reject_capability(device, "intro" if module == "openings" else "credits")
        return result


def _credits_backend(file, device):
    if not device:
        return "cpu"
    if device.type == "nvidia" and normalize_video_codec(file.codec) not in device.decoders:
        return "compute" if device.adapter else "cpu"
    return device.type


async def _ending(file: MediaFile, film: bool, device: HardwareDevice | None) -> Result:
    duration = file.duration
    if not duration or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Invalid duration")
    intervals = await _worker(
        "credits",
        device,
        str(await asyncio.to_thread(Path(file.file_path).resolve)),
        str(duration),
        "film" if film else "episode",
        _credits_backend(file, device),
    )
    segments = []
    previous = 0
    for start, end in intervals:
        a, b = round(start * 1000), round(end * 1000)
        if not previous <= a < b <= round(duration * 1000):
            raise ValueError("Invalid interval")
        segments.append(MediaSegment(kind="credits", start_ms=a, end_ms=b, automatic=True))
        previous = b
    return Result(segments)


def _manifest(files, season, numbers, device=None):
    decoders = device.decoders if device and device.type == "nvidia" else set()
    return json.dumps([
        {
            "path": str(Path(f.file_path).absolute()),
            "duration": f.duration,
            "season": season,
            "episode": n,
            "cuda_decode": normalize_video_codec(f.codec) in decoders,
        }
        for f, n in zip(files, numbers, strict=True)
    ]).encode()


async def _openings(files, season, device, episodes):
    numbers = [episodes.get(f.id) for f in files] if episodes else []
    if (
        not season
        or len(numbers) < 4
        or None in numbers
        or len(set(numbers)) != len(files)
        or any(not f.duration or not math.isfinite(f.duration) or f.duration < 60 for f in files)
    ):
        return await analyze_openings(files, "intro", season, None, episodes)

    payload = await asyncio.to_thread(_manifest, files, season, numbers, device)
    for target in [device, None] if device else [None]:
        try:
            markers = await _worker("openings", target, payload=payload, timeout=max(600, len(files) * 90))
            results = {}
            for file, marker in zip(files, markers, strict=True):
                segments = []
                if marker is not None:
                    start, end = marker
                    a, b = round(start * 1000), round(end * 1000)
                    if not 0 <= a < b <= round(file.duration * 1000):
                        raise ValueError("Invalid opening interval")
                    segments.append(MediaSegment(kind="intro", start_ms=a, end_ms=b, automatic=True))
                results[file.id] = Result(segments)
            if device and target is None:
                get_transcoder().scheduler.reject_capability(device, "intro")
            return results
        except (ValueError, RuntimeError, OSError, TimeoutError, OverflowError, TypeError) as exc:
            logging.getLogger(__name__).warning(
                "Opening worker failed (%s), retrying with %s", type(exc).__name__, "CPU" if target else "Chromaprint"
            )
    return await analyze_openings(files, "intro", season, None, episodes)


async def analyze(
    files: list[MediaFile],
    kind: str,
    season: str,
    device: HardwareDevice | None,
    episodes: dict[int, int] | None = None,
) -> dict[int, Result]:
    if kind == "intro":
        results = await _openings(files, season, device, episodes)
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


async def recover_intros(targets, references, device):
    """Run optional recovery in isolation. Never publish an unvalidated or automatic skip."""
    if not targets or len(targets) + len(references) < 3:
        return {}
    items = await asyncio.to_thread(_recovery_manifest, targets + references, device)
    try:
        predictions = await _worker(
            "openings", device, payload=json.dumps({"recovery": items}).encode(), timeout=max(600, len(targets) * 90)
        )
        hits = {}
        for file, _, _ in targets:
            marker = predictions.get(str(file.id))
            if marker:
                a, b = (round(t * 1000) for t in marker)
                if 0 <= a < b <= round(file.duration * 1000) and 5000 <= b - a <= 240000:
                    hits[file.id] = Result([MediaSegment(kind="intro", start_ms=a, end_ms=b, automatic=False)])
        return hits
    except (ValueError, TypeError, RuntimeError, TimeoutError, OSError, OverflowError, AttributeError) as exc:
        logging.getLogger(__name__).warning("Intro recovery unavailable (%s)", type(exc).__name__)
        return {}


def _recovery_manifest(files, device):
    decoders = device.decoders if device and device.type == "nvidia" else set()
    return [
        {
            "episode": file.id,  # File IDs cannot collide across seasons.
            "path": str(Path(file.file_path).absolute()),
            "duration": file.duration,
            "premiere": premiere,
            "marker": marker,
            "cuda_decode": normalize_video_codec(file.codec) in decoders,
        }
        for file, premiere, marker in files
    ]
