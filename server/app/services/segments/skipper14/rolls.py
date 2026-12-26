# SPDX-License-Identifier: GPL-3.0-only
# Python port of Intro Skipper (contributors), modified for Ferelix, 2026-12-24.
"""MovieRolls and CreditsCandidateCombiner from the V14 runner."""

import asyncio
from dataclasses import dataclass
from itertools import pairwise


@dataclass
class Part:
    start: float
    end: float
    source: str = "black"


def combine(parts: list[Part], end: float, movie: bool = False) -> list[Part]:
    chapters = [p for p in parts if p.source == "chapter" and p.end > max(0, p.start)]
    limits = sorted(
        p.end for p in chapters if p.end < end - 0.5 and not any(q.start - 0.5 <= p.end < q.end - 0.5 for q in chapters)
    )
    merged: list[Part] = []
    visual = []
    for p in sorted(parts, key=lambda x: x.start):
        cap = next((x for x in limits if x > p.start + 0.5), p.end)
        stop = p.end if p.source == "chapter" else min(p.end, cap)
        if stop - p.start < 15 or stop <= 0:
            continue
        if not movie and end - 15 < stop < end and not any(x >= stop - 0.5 for x in limits):
            stop = end
        key = p.source in ("black", "card")
        if (
            merged
            and p.start <= merged[-1].end + 20
            and not any(merged[-1].end - 0.5 <= x <= p.start + 0.5 for x in limits)
        ):
            merged[-1].end = max(merged[-1].end, stop)
            merged[-1].source = "combined"
            visual[-1] &= key
        else:
            merged.append(Part(p.start, stop, p.source))
            visual.append(key)
    kept: list[Part] = []
    for p, key in reversed(list(zip(merged, visual, strict=True))):
        if key and kept and kept[-1].start - p.end > 180:
            continue
        kept.append(p)
    return kept[::-1]


def bridge(pages, start, end):
    if not 0 < end - start <= 180:
        return False
    gap = [f for f in pages if start < f.time < end]
    if (
        len(gap) >= 3
        and all(f.visual and f.black >= 60 and f.low <= 25 and f.rows >= 10 for f in gap)
        and all(b - a <= 5 for a, b in pairwise([start, *(f.time for f in gap), end]))
    ):
        return True
    if end - start > 120:
        return False
    i = next((j for j in reversed(range(len(pages))) if pages[j].time <= start), -1)
    j = next((j for j, f in enumerate(pages) if f.time >= end), -1)
    if i < 0 or j - i < 6:
        return False
    ink = pages[i]
    span = pages[i : j + 1]
    if any(not 0 < b.time - a.time <= 11 for a, b in pairwise(span)):
        return False
    if any(
        not f.visual or f.low > 20 or f.black < 80 or abs(f.low - ink.low) > 2 or abs(f.peak - ink.peak) > 4
        for f in span
    ):
        return False
    return all(f.rows >= 10 for f in span) or (
        j - i >= 9
        and 60 <= ink.peak <= 100
        and all(85 <= f.black <= 95 and f.high <= 48 and 0.2 <= f.color / (100 - f.black) <= 0.5 for f in span)
    )


def illustrated(pages, offset, duration):
    for end in reversed(range(len(pages))):
        anchor = pages[end]
        if duration - (anchor.time + offset) > 90:
            break
        if not anchor.visual or anchor.rows < 10:
            continue
        dense = 0
        first = None
        next_dense = anchor.time
        for i in range(end, -1, -1):
            f = pages[i]
            if (
                next_dense - f.time > 45
                or (i < end and pages[i + 1].time - f.time > 22)
                or not f.visual
                or f.low < 55
                or not 70 <= f.high <= 195
                or f.color > 26
                or f.high - f.low > 80
                or abs(f.high - anchor.high) > 16
            ):
                break
            if f.rows >= 10:
                dense += 1
                next_dense = f.time
            if dense >= 10 and dense * 4 >= (end - i + 1) * 3 and anchor.time - f.time >= 120:
                first = i
        if first is None:
            continue
        start = pages[first].time
        if anchor.color <= 8:
            for i in reversed(range(first)):
                f = pages[i]
                if (
                    pages[i + 1].time - f.time > 22
                    or start - f.time > 45
                    or not f.visual
                    or f.low < 55
                    or f.color > 8
                    or abs(f.high - anchor.high) > 10
                    or abs(f.color - anchor.color) > 2
                ):
                    break
                if f.rows:
                    start = f.time
        return [Part(start + offset, anchor.time + offset, "card")]
    return []


def refine(pages, offset, duration, parts):
    if not parts:
        return illustrated(pages, offset, duration)
    for i in reversed(range(1, len(parts))):
        a, b = parts[i - 1 : i + 1]
        if a.source == b.source == "black" and bridge(pages, a.end - offset, b.start - offset):
            a.end = b.end
            parts.pop(i)
    last = max(parts, key=lambda p: p.end)
    previous = last.end
    peak = None
    count = dense = 0
    for f in pages:
        t = f.time + offset
        if t <= previous:
            continue
        if (
            t - previous > (22 if count else 11)
            or not f.visual
            or f.low > 20
            or f.peak < 80
            or f.color > 8
            or f.black < 70
            or f.rows < 3
            or (peak is not None and abs(f.peak - peak) > 8)
        ):
            break
        previous = t
        peak = peak or f.peak
        count += 1
        if f.rows >= 10:
            dense += 1
            if dense >= 6 and dense * 4 >= count * 3:
                last.end = t
    return parts


def guard(pages, offset, parts):
    for p in parts:
        inside = [f for f in pages if p.start - 0.002 <= f.time + offset <= p.end + 0.002]
        dense = [f for f in inside if f.visual and f.rows >= 10 and f.low <= 25]
        if len(dense) < 8:
            continue
        mid = len(dense) // 2
        peak = sorted(f.peak for f in dense)[mid]
        for i, f in enumerate(inside):
            if f.visual and f.rows < 8 and f.color >= 2 and f.high - f.low >= 8 and f.peak > peak + 20:
                if f.time < dense[mid].time:
                    p.start = max(p.start, offset + inside[i + 1].time)
                else:
                    p.end = min(p.end, offset + inside[i - 1].time)
                    break
    return [p for p in parts if p.end - p.start >= 15]


def montage(part: Part, measured: list[tuple[float, float]]) -> list[Part] | None:
    """Repeated cuts between title cards can fall entirely between keyframes.

    Use only continuous runs inside the existing blackdetect windows. Audio
    often starts during a trailer and must not extend across those cuts.
    """
    ranges = [(max(a, part.start), min(b, part.end)) for a, b in measured if a < part.end and b > part.start]
    cards = [(a, b) for a, b in ranges if b - a >= 1]
    if sum(c - b >= 1 for (_, b), (c, _) in pairwise(cards)) < 3:
        return None
    return [Part(a, b, "protected") for a, b in cards if b - a >= 15]


def protect_insets(pages, offset, parts, measured=None):
    """Keep live pictures bracketed by dark titles out of merged ranges."""
    result = []
    for part in parts:
        if measured and (verified := montage(part, measured)) is not None:
            result.extend(verified)
            continue
        inside = [f for f in pages if f.visual and part.start <= offset + f.time <= part.end]
        start = part.start
        left = None
        picture = False
        for f in inside:
            if f.black >= 85 and f.low <= 25 and f.peak >= 64:
                if picture and left is not None:
                    stop = offset + left.time
                    if stop - start >= 15:
                        result.append(Part(start, stop, "protected"))
                    start = offset + f.time
                picture = False
                left = f
            elif left is not None and f.black < 50 and (f.high - f.low >= 100 or f.color >= 15):
                picture = True
        if start == part.start:
            result.append(part)
        elif part.end - start >= 15:
            result.append(Part(start, part.end, "protected"))
    return result


async def join_title_cards(reader, parts: list[Part]) -> list[Part]:
    """A dense legal card can break blackdetect. Verify its entire duration."""
    result: list[Part] = []
    for part in parts:
        if result and result[-1].source == part.source == "protected" and 0 < part.start - result[-1].end <= 6:
            a, b = result[-1].end, part.start
            try:
                frames = await reader.detail(a, b)
            except RuntimeError, TimeoutError, OSError, ValueError, asyncio.IncompleteReadError:
                frames = []
            if (
                frames
                and frames[0].time - a <= 0.1
                and b - frames[-1].time <= 0.1
                and all(0 < y.time - x.time <= 0.1 for x, y in pairwise(frames))
                and all(p.black >= 60 and p.low <= 25 and p.rows >= 8 and p.color <= 8 for p in frames)
            ):
                result[-1].end = part.end
                continue
        result.append(part)
    return result
