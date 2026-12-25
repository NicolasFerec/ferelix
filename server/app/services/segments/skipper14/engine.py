# SPDX-License-Identifier: GPL-3.0-only
# Python port of Intro Skipper (contributors), modified for Ferelix, 2026-12-24.
"""V14 runner entry points. File order defines episode numbers."""

import asyncio
import math
from dataclasses import dataclass

from app.models import MediaFile
from app.models.segments import MediaSegment
from app.services.transcoding.hardware import HardwareDevice

from ..chapters import delay
from . import fingerprint, movie, rolls, scan, timing
from .video import Reader


@dataclass
class Result:
    segments: list[MediaSegment]
    error: str | None = None


ERRORS = (RuntimeError, TimeoutError, OSError, ValueError, asyncio.IncompleteReadError)


async def before(reader, p, limits):
    a = max(reader.offset, p.start - 20)
    try:
        intervals = await reader.intervals(a, p.start + 1, 85)
    except ERRORS:
        return
    reach = p.start - 1
    start = None
    for x, y in sorted(intervals, reverse=True):
        if x >= p.start:
            continue
        if y < reach:
            break
        start = x
        reach = x - 1
    if start is not None and start >= a + 1 and fingerprint.cap(limits, start) == fingerprint.cap(limits, p.start):
        p.start = start


async def ending(file, device, stream, chapter, preview, audio, limits, failed):
    reader = Reader(file.file_path, file.duration, False, device)
    reader.stream = stream
    pages = []
    measured = []
    candidates = [chapter] if chapter else []
    try:
        pages = await reader.keys()
        _, parts = await scan.detect(reader, pages, measured)
        for p in parts:
            if p.source == "card" and preview and p.start < preview.end and preview.start < p.end:
                if p.start >= preview.start:
                    continue
                p.end = preview.start
            candidates.append(p)
    except ERRORS:
        failed = True
    if audio:
        await before(reader, audio, limits)
        candidates.append(audio)
    if failed and not candidates:
        raise RuntimeError("Episode analysis failed")
    protected = rolls.protect_insets(pages, reader.offset, rolls.combine(candidates, file.duration), measured)
    return await rolls.join_title_cards(reader, protected)


async def render(parts, file, credits, duration):
    segments = []
    for p in parts:
        if p.end <= p.start:
            continue
        if not 0 <= p.start < p.end <= duration + 0.001:
            raise ValueError("Invalid segment interval")
        a, b = round(p.start * 1000), round(p.end * 1000)
        if credits and p.source == "chapter" and b == round(duration * 1000):
            delta = await delay(file.file_path, a)
            if 0 < delta < b - a:
                a += delta
        if b <= a:
            raise ValueError("Empty segment")
        segments.append(MediaSegment(kind="credits" if credits else "intro", start_ms=a, end_ms=b))
    return Result(segments)


async def analyze(
    files: list[MediaFile],
    kind: str,
    season: str,
    device: HardwareDevice | None,
    episodes: dict[int, int] | None = None,
) -> dict[int, Result]:
    if not files or kind not in {"intro", "credits"} or (kind == "intro" and not season):
        raise ValueError("Invalid group")
    result = {}
    valid = []
    chapters = {}
    streams = {}
    named = {}
    limits = {}
    pending = set()
    credits = kind == "credits"
    for f in files:
        try:
            if not f.duration or not math.isfinite(f.duration) or f.duration <= 0:
                raise ValueError("Invalid media duration")
            if season:
                ch, streams[f.id] = await timing.embedded(f)
                chapters[f.id] = ch
                part = named[f.id] = timing.chapter(ch, f.duration, kind)
                limits[f.id] = [part.end] if part and credits and part.end < f.duration - 0.5 else []
                if not part:
                    pending.add(f.id)
                elif credits:
                    preview = timing.chapter(ch, f.duration, "preview", part.end)
                    if (preview.start if preview else f.duration) - part.end >= 15:
                        pending.add(f.id)
            valid.append(f)
        except ERRORS as exc:
            result[f.id] = Result([], str(exc))
    shifted = {f.id: [t - max(0, f.duration - 450) for t in limits[f.id]] for f in valid if season and f.duration}
    audio, failed = await fingerprint.match(valid, pending, credits, shifted, episodes or {})
    for file in valid:
        key = file.id
        duration = file.duration
        assert duration
        try:
            if not season:
                reader = Reader(file.file_path, duration, True, device)
                parts = await movie.locate(reader)
            else:
                ch = chapters[key]
                if key not in pending:
                    parts = [named[key]]
                elif credits:
                    parts = await ending(
                        file,
                        device,
                        streams[key],
                        named[key],
                        timing.chapter(ch, duration, "preview"),
                        audio.get(key),
                        limits[key],
                        key in failed,
                    )
                elif key in failed:
                    raise RuntimeError("Fingerprint unavailable")
                else:
                    parts = [audio[key]] if key in audio else []
                opening = None if credits else (streams[key], device)
                parts = [await timing.adjust(file, ch, p, streams[key].get("codec_name"), opening) for p in parts if p]
            result[key] = await render(parts, file, credits, duration)
        except ERRORS as exc:
            result[key] = Result([], str(exc))
    return result
