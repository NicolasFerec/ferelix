"""Find contiguous pages of credits. Gaps containing scenes must stay playable."""

import contextlib
from dataclasses import dataclass, replace
from itertools import pairwise
from statistics import median

from ..extract import video_end
from . import cards, rolls, scan
from .rolls import Part
from .video import Page, Reader


@dataclass(frozen=True)
class Roll:
    first: int
    last: int
    illustrated: bool = False


def dark(f: Page) -> bool:
    # Very dim titles may have too little contrast for the stroke counter.
    return (
        f.low <= 27
        and f.darkness >= 0.60
        and f.color <= 12
        and (
            f.rows >= 2
            or (f.darkness >= 0.95 and f.peak >= 64)
            or (f.darkness >= 0.84 and 55 <= f.peak <= 105 and f.high <= 54)
        )
    )


def runs(frames: list[Page], illustrated: bool):
    first = None
    for i, f in enumerate(frames):
        page = (f.low >= 46 and f.color <= 7 and f.high - f.low <= 85) if illustrated else dark(f)
        # Allow short black separators between successive cards only.
        if not illustrated and first is not None and f.blank:
            future = next((x for x in frames[i + 1 : i + 5] if not x.blank), None)
            page = future is not None and dark(future) and future.time - frames[i - 1].time <= 22
        if first is not None and (not page or f.time - frames[i - 1].time > 24):
            yield Roll(first, i - 1, illustrated)
            first = None
        if first is None and page:
            first = i
    if first is not None:
        yield Roll(first, len(frames) - 1, illustrated)


def confirmed(frames: list[Page], block: Roll) -> bool:
    pages = frames[block.first : block.last + 1]
    duration = pages[-1].time - pages[0].time
    if len(pages) < 3 or duration < 12:
        return False
    if block.illustrated:
        # Distinguish drawn credits from bright, desaturated dialogue shots.
        return (
            duration >= 120
            and sum(f.rows >= 6 for f in pages) >= 6
            and max(f.high for f in pages) - min(f.high for f in pages) <= 35
        )
    if duration < 25 and sum(f.rows >= 5 for f in pages) < 6:
        return False
    if sum(f.rows >= 4 for f in pages) >= max(2, len(pages) // 5):
        return True
    # Dim, coloured type. Require sustained evidence of a stable ink colour,
    # including a change in coverage rather than a static black frame.
    return (
        duration >= 60
        and len(pages) >= 6
        and all(55 <= f.peak <= 105 for f in pages)
        and max(f.peak for f in pages) - min(f.peak for f in pages) <= 12
        and max(f.darkness for f in pages) - min(f.darkness for f in pages) > 0.03
    )


def detect(frames: list[Page]) -> list[Roll]:
    found = []
    # Estimate the normal ink level over the complete tail. A brief final
    # run separated by a long GOP may not have enough dense pages on its own.
    dense = [p.peak for p in frames if dark(p) and p.rows >= 8]
    ink = median(dense) if len(dense) >= 5 else None
    for block in runs(frames, False):
        pages = frames[block.first : block.last + 1]
        if len(pages) < 3:
            continue
        first = block.first
        for i in range(block.first, block.last + 1):
            f = frames[i]
            # A bright inset can occupy only a few percent of an otherwise
            # black page. Never merge across its timestamp.
            bright_inset = ink and f.rows < 8 and f.peak > ink + 20 and f.high > f.low + 6
            dim_to_bright = i - first >= 6 and f.peak > 125 and all(55 <= p.peak <= 105 for p in frames[i - 6 : i])
            if bright_inset or dim_to_bright:
                if i > first:
                    found.append(Roll(first, i - 1))
                first = i + 1
        if first <= block.last:
            found.append(Roll(first, block.last))
    rolls = [r for r in found if confirmed(frames, r)]
    if not rolls:
        rolls = [r for r in runs(frames, True) if confirmed(frames, r)]
    return rolls


def boundary(frames: list[Page], target: Page) -> float:
    # Walk back from a confirmed title page only through similar dark frames.
    # An unconfirmed fade or a missing sample must not move the marker earlier.
    start = target.time
    for f in reversed(frames):
        if f.time > start:
            continue
        if start - f.time > 0.25 or f.darkness < 0.6 or f.low > 27 or f.color > 12:
            break
        if not f.blank and (abs(f.peak - target.peak) > 24 or f.high > max(55, target.high + 16)):
            break
        start = f.time
        if f.change >= 28:
            break
    return start


def continuous(samples: list[Page], start: float, end: float) -> bool:
    return bool(
        samples
        and samples[0].time - start <= 0.15
        and end - samples[-1].time <= 0.15
        and all(b.time - a.time <= 0.15 for a, b in pairwise(samples))
    )


def uninterrupted(samples: list[Page], left: Page, right: Page) -> bool:
    """Require dense type with consistent ink throughout a missing GOP."""
    if not continuous(samples, left.time, right.time):
        return False
    ink = max(left.peak, right.peak)
    return all(dark(f) and not f.blank and f.rows >= 2 and f.peak <= ink + 15 and f.change < 28 for f in samples)


async def join_verified(reader: Reader, keys: list[Page], rolls: list[Roll]) -> list[Roll]:
    result: list[Roll] = []
    for roll in rolls:
        if result and not roll.illustrated and result[-1].last + 1 == roll.first:
            left, right = keys[result[-1].last], keys[roll.first]
            if 24 < right.time - left.time <= 40 and abs(left.peak - right.peak) <= 20:
                gap = await reader.detail(left.time, right.time)
                if uninterrupted(gap, left, right):
                    result[-1] = Roll(result[-1].first, roll.last)
                    continue
        result.append(roll)
    return result


def illustrated_start(samples: list[Page]) -> float | None:
    # Establish the drawing's own edge count before looking for new bands.
    background: list[Page] = []
    baseline = None
    onset = None
    for f in samples:
        if f.color > 8 or f.low < 46 or f.change > 1:
            background.clear()
            baseline = onset = None
            continue
        if baseline is None:
            background.append(f)
            if f.time - background[0].time >= 0.4:
                baseline = median(x.rows for x in background)
            continue
        if f.rows < max(2, baseline + 1):
            onset = None
        elif onset is None:
            onset = f.time
        elif f.time - onset >= 0.65:
            return onset
    return None


def card_start(samples: list[Page], page: Page) -> float:
    # A fade between cards lowers the peak, even when the background
    # never changes. Extend only to sustained ink on nearly pure black.
    start = boundary(samples, page)
    last = page.time
    confirmed = None
    for f in reversed(samples):
        if f.time > last:
            continue
        if last - f.time > 0.15 or f.darkness < 0.93 or f.high > 28 or f.color > 3 or f.peak > page.peak + 20:
            break
        last = f.time
        if f.peak < max(55, page.peak * 0.55):
            confirmed = None
        elif confirmed is None:
            confirmed = last
        elif confirmed - last >= 0.4 or (
            confirmed - last >= 0.3
            and f.darkness >= 0.98
            and f.high <= 22
            and f.color <= 0.5
            and abs(f.peak - page.peak) <= 12
        ):
            # A brief title before a fade can still be a strong match if
            # its ink and nearly uniform background agree with the roll.
            start = min(start, last)
        if f.change >= 28:
            break
    return start


def static_card(samples: list[Page]) -> bool:
    """A final legal card needs sustained, stationary lettering on a flat field."""
    if not samples or not 2 <= samples[-1].time - samples[0].time <= 10:
        return False
    anchor = samples[0]
    return all(
        p.rows >= 6
        and abs(p.rows - anchor.rows) <= 1
        and p.high - p.low <= 20
        and p.peak - p.high >= 50
        and abs(p.high - anchor.high) <= 3
        and abs(p.color - anchor.color) <= 1
        and (i == 0 or (p.change <= 1 and p.time - samples[i - 1].time <= 0.15))
        for i, p in enumerate(samples)
    )


def last_title(samples: list[Page], page: Page, end: float) -> float:
    """Stop at the last verified title, before any fade into a scene."""
    last = page.time
    blank_start = None
    for i, f in enumerate(samples):
        if f.time - last > 0.15:
            break
        if f.change >= 28:
            if blank_start is not None and last - blank_start >= 0.5 and static_card(samples[i:]):
                last = samples[-1].time
            break
        if not f.blank:
            blank_start = None
        elif blank_start is None:
            blank_start = f.time
        # Small fading titles can lose every detectable edge. Only follow
        # them through an almost pure black, low-chroma background.
        fade = f.darkness >= 0.96 and f.high <= 24 and f.color <= 1
        if not f.blank and (
            (
                f.peak > page.peak + 20
                and not (f.darkness >= 0.94 and f.color <= 1 and f.high <= 22 and f.rows >= 3 and f.change < 1)
            )
            or (not fade and (not dark(f) or (f.rows < 4 and f.high > f.low + 12)))
        ):
            break
        last = f.time
    return min(last, end)


async def movie_bounds(reader: Reader, keys: list[Page], roll: Roll, duration: float) -> tuple[float, float] | None:
    page, final = keys[roll.first], keys[roll.last]
    left, right = page.time, final.time
    if roll.illustrated:
        stop = min(right, left + 22)
        detail = await reader.detail(left, stop)
        if not continuous(detail, left, stop):
            return None
        onset = illustrated_start(detail)
        if onset is None:
            return None
        return onset, right
    if roll.first and not dark(keys[roll.first - 1]):
        prev = keys[roll.first - 1]
        if left - prev.time > 0.25:
            window = await reader.detail(max(prev.time, left - 22), left, 480)
            left = card_start(window, page)
    following = keys[roll.last + 1] if roll.last + 1 < len(keys) else None
    stop = min(right + 12, following.time if following else duration)
    if following and following.blank and roll.last + 2 < len(keys) and keys[roll.last + 2].blank:
        stop = min(right + 22, keys[roll.last + 2].time)
    if stop - right > 0.25 and (not following or not dark(following)):
        detail = await reader.detail(right, stop)
        right = last_title(detail, final, stop)
    return left, right


async def tail(reader: Reader) -> list[Page]:
    """Preserve existing keyframes when the container outlasts the video."""
    pages = await reader.keys()
    if not pages or reader.duration - reader.offset - pages[-1].time > 35:
        # Late audio/subtitles can move the search window past the video.
        # Keep the GPU results and read only the missing prefix.
        end = await video_end(reader.path, reader.duration)
        old = reader.offset
        reader.duration = end
        reader.offset = max(0, end - 900)
        if reader.offset < old:
            prefix = await reader.keys(min(end, old))
            pages = [p for p in prefix if p.time + reader.offset < old] + [
                replace(p, time=p.time + old - reader.offset) for p in pages if p.time + old <= end
            ]
        # No random access point in the remaining video. Only decode the
        # uncovered suffix, keeping at most one observation per second.
        last = reader.offset + pages[-1].time if pages else reader.offset
        if end - last > 35:
            detail = await reader.detail(last, end)
            for p in detail:
                t = p.time - reader.offset
                if not pages or t - pages[-1].time >= 1:
                    pages.append(replace(p, time=t))
        if not pages:
            raise RuntimeError("No video frames in credits window")
    return pages


async def locate(reader: Reader) -> list[Part]:
    """Reuse the keyframe pass for both the text detector and the V14 fallback."""
    pages = await tail(reader)
    keys = [
        replace(p, time=p.time + reader.offset)
        for p in pages
        if p.visual and 0 <= p.time + reader.offset <= reader.duration
    ]
    blocks = await join_verified(reader, keys, detect(keys))
    parts = []
    for block in blocks:
        bounds = await movie_bounds(reader, keys, block, reader.duration)
        if bounds:
            start, end = bounds
            if end - start >= 12:
                parts.append(Part(start, end, "card" if block.illustrated else "black"))
    # Separated runs are kept distinct. The generic combiner bridges up to
    # twenty seconds, which can include a live-action scene.
    if parts:
        with contextlib.suppress(OSError, RuntimeError, TimeoutError, ValueError):
            await cards.extend(reader, keys, parts)
        if parts[0].source == "black":
            try:
                return await cards.preceding(reader, keys, parts[0]) + parts
            except OSError, RuntimeError, TimeoutError, ValueError:
                pass
        return parts
    if blocks:
        return []
    _, raw = await scan.detect(reader, pages)
    guarded = rolls.guard(pages, reader.offset, rolls.combine(raw, reader.duration, True))
    return rolls.protect_insets(pages, reader.offset, guarded)
