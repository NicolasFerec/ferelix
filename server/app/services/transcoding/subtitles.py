"""Subtitle extraction helpers."""

import asyncio
import base64
import contextlib
import json
import logging
import subprocess
import tempfile
import uuid
from pathlib import Path
from weakref import WeakValueDictionary

logger = logging.getLogger(__name__)
EXTRACTION_TIMEOUT_SECONDS = 30.0
_extraction_locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()


def _valid_subtitle(path: Path) -> bool:
    try:
        if path.suffix == ".ass":
            return path.stat().st_size > 0
        with path.open("rb") as subtitle:
            return subtitle.read(6) == b"WEBVTT"
    except OSError:
        return False


async def extract_subtitle_to_webvtt(
    ffmpeg_path: str,
    media_file_path: str,
    subtitle_stream_index: int,
    output_path: str,
) -> bool:
    """Deduplicate extraction and publish only complete WebVTT files, within 30s.

    The lock is process-local, matching the server's single-worker contract.
    Cancellation of the extractor kills/reaps FFmpeg; another waiting request
    can then retry. Waiting for another extraction consumes the same deadline.
    """
    output = await asyncio.to_thread(Path(output_path).absolute)
    lock = _extraction_locks.setdefault(str(output), asyncio.Lock())
    try:
        async with asyncio.timeout(EXTRACTION_TIMEOUT_SECONDS), lock:
            if await asyncio.to_thread(_valid_subtitle, output):
                return True
            return await _extract_atomic(ffmpeg_path, media_file_path, subtitle_stream_index, output)
    except TimeoutError:
        logger.warning("Subtitle extraction exceeded %.0fs for %s", EXTRACTION_TIMEOUT_SECONDS, media_file_path)
        return False
    except Exception:
        logger.exception("Subtitle extraction error for %s", media_file_path)
        return False


async def _extract_atomic(ffmpeg_path: str, source: str, stream_index: int, output: Path) -> bool:
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.name}.{uuid.uuid4().hex}.tmp{output.suffix}")
    fmt = "ass" if output.suffix == ".ass" else "webvtt"
    cmd = [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-i",
        source,
        "-map",
        f"0:{stream_index}",
        "-c:s",
        fmt,
        "-f",
        fmt,
        str(temporary),
    ]
    process = None
    try:
        spawning = asyncio.create_task(
            asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        )
        try:
            process = await asyncio.shield(spawning)
        except asyncio.CancelledError:
            # Recover the handle even if cancellation arrives between fork/exec
            # and create_subprocess_exec returning it, then clean it up below.
            process = await spawning
            raise
        _stdout, stderr = await process.communicate()
        if process.returncode == 0 and await asyncio.to_thread(_valid_subtitle, temporary):
            temporary.replace(output)
            logger.info("Successfully extracted subtitle to %s", output)
            return True

        logger.error("Subtitle extraction failed: %s", stderr.decode("utf-8", errors="ignore"))
        return False
    finally:
        if process is not None and process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.communicate()
        temporary.unlink(missing_ok=True)


def shift_subtitles(text: str, offset_ms: int, ass: bool) -> str:
    """Map original timestamps onto the restarted HLS timeline without rewriting the cache."""
    if offset_ms == 0:
        return text

    def shift(value: str) -> int:
        parts = value.replace(",", ".").split(":")
        return (
            round(float(parts[-1]) * 1000)
            + int(parts[-2]) * 60000
            + (int(parts[-3]) * 3600000 if len(parts) > 2 else 0)
            - offset_ms
        )

    def stamp(ms: int) -> str:
        hours, rest = divmod(max(ms, 0), 3600000)
        minutes, rest = divmod(rest, 60000)
        seconds, fraction = divmod(rest, 1000)
        if ass:
            return f"{hours}:{minutes:02}:{seconds:02}.{fraction // 10:02}"
        return f"{hours:02}:{minutes:02}:{seconds:02}.{fraction:03}"

    output = []
    if ass:
        for line in text.splitlines():
            if line.startswith("Dialogue:"):
                layer, start, end, body = line.split(",", 3)
                if shift(end) <= 0:
                    continue
                line = f"{layer},{stamp(shift(start))},{stamp(shift(end))},{body}"
            output.append(line)
        return "\n".join(output) + "\n"
    for block in text.split("\n\n"):
        lines = block.splitlines()
        for i, line in enumerate(lines):
            if " --> " in line:
                start, _, tail = line.partition(" --> ")
                end, space, style = tail.partition(" ")
                if shift(end) <= 0:
                    lines = []
                else:
                    lines[i] = f"{stamp(shift(start))} --> {stamp(shift(end))}{space}{style}"
                break
        if lines:
            output.append("\n".join(lines))
    return "\n\n".join(output) + "\n"


def attachment_fonts(source: Path, ffmpeg: str) -> dict[str, str]:
    """Bounded font collection. Never use an embedded filename as a filesystem path."""
    data = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "t",
            "-show_entries",
            "stream=index,codec_name,extradata_size",
            "-of",
            "json",
            str(source),
        ],
        capture_output=True,
        timeout=10,
        check=True,
    )
    total = 0
    with tempfile.TemporaryDirectory() as temp:
        cmd = [ffmpeg, "-v", "error", "-nostdin", "-y"]
        paths = []
        for stream in json.loads(data.stdout).get("streams", []):
            size = stream.get("extradata_size", 0)
            codec = stream.get("codec_name")
            if (
                codec not in {"ttf", "otf"}
                or not 0 < size <= 8_000_000
                or total + size > 20_000_000
                or len(paths) >= 32
            ):
                continue
            total += size
            path = Path(temp) / f"font{len(paths)}.{codec}"
            paths.append(path)
            cmd.extend([f"-dump_attachment:{int(stream['index'])}", str(path)])
        if not paths:
            return {}
        subprocess.run(
            [*cmd, "-i", str(source), "-t", "0", "-map", "0:v:0", "-c", "copy", "-f", "null", "-"],
            capture_output=True,
            timeout=15,
            check=True,
        )
        return {
            p.name: base64.b64encode(p.read_bytes()).decode("ascii")
            for p in paths
            if p.exists() and p.stat().st_size <= 8_000_000
        }
