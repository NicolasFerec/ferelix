# SPDX-License-Identifier: GPL-3.0-only
# Python port of Intro Skipper (contributors), modified for Ferelix, 2026-12-24.
"""V14 runner entry points. File order defines episode numbers."""

import asyncio
import math
from dataclasses import dataclass

from app.models import MediaFile
from app.models.segments import MediaSegment
from app.services.transcoding.hardware import HardwareDevice

from . import fingerprint, movie, rolls, scan, timing
from .video import Reader


@dataclass
class Result:
    segments: list[MediaSegment]
    error: str | None = None


ERRORS = (RuntimeError, TimeoutError, OSError, ValueError, asyncio.IncompleteReadError)


async def ending(file, device, stream, preview):
    reader = Reader(file.file_path, file.duration, False, device)
    reader.stream = stream
    measured = []
    candidates = []
    pages = await reader.keys()
    _, parts = await scan.detect(reader, pages, measured)
    for p in parts:
        if p.source == "card" and preview and p.start < preview.end and preview.start < p.end:
            if p.start >= preview.start:
                continue
            p.end = preview.start
        candidates.append(p)
    protected = rolls.protect_insets(pages, reader.offset, rolls.combine(candidates, file.duration), measured)
    return await rolls.join_title_cards(reader, protected)


def render(parts, file, credits, duration):
    segments = []
    for p in parts:
        if p.end <= p.start:
            continue
        if not 0 <= p.start < p.end <= duration + 0.001:
            raise ValueError("Invalid segment interval")
        a, b = round(p.start * 1000), round(p.end * 1000)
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
    limits = {}
    pending = set()
    credits = kind == "credits"
    for f in files:
        try:
            if not f.duration or not math.isfinite(f.duration) or f.duration <= 0:
                raise ValueError("Invalid media duration")
            if season:
                try:
                    ch, streams[f.id] = await timing.embedded(f)
                except (*ERRORS, KeyError, TypeError, AttributeError):
                    # An unreadable chapter table cannot veto a content match.
                    ch, streams[f.id] = [], {}
                chapters[f.id] = ch
                limits[f.id] = []
                if not credits:
                    pending.add(f.id)
            valid.append(f)
        except ERRORS as exc:
            result[f.id] = Result([], str(exc))
    audio, failed = (
        await fingerprint.match(valid, pending, False, limits, episodes or {}) if not credits else ({}, set())
    )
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
                if credits:
                    parts = await ending(file, device, streams[key], timing.chapter(ch, duration, "preview"))
                elif key in failed:
                    raise RuntimeError("Fingerprint unavailable")
                else:
                    parts = [audio[key]] if key in audio else []
                opening = None if credits else (streams[key], device)
                parts = [await timing.adjust(file, ch, p, streams[key].get("codec_name"), opening) for p in parts if p]
            result[key] = render(parts, file, credits, duration)
        except ERRORS as exc:
            result[key] = Result([], str(exc))
    return result
