"""Conservative extra movie credits before a confirmed dark roll."""

from itertools import pairwise

from .rolls import Part
from .video import Page, Reader


def flat_title(p: Page) -> bool:
    # A saturated field with a narrow luminance range and contrasting ink.
    return p.color >= 40 and p.high - p.low <= 20 and p.rows >= 1 and p.peak >= p.high + 40


def animated(keys: list[Page]) -> list[Part]:
    cards = [p for p in keys if flat_title(p)]
    groups: list[list[Page]] = []
    for p in cards:
        if not groups or p.time - groups[-1][-1].time > 12:
            groups.append([])
        groups[-1].append(p)
    parts = []
    for group in groups:
        a, b = group[0].time, group[-1].time
        if len(group) < 4 or b - a < 12 or max(p.low for p in group) - min(p.low for p in group) < 25:
            continue
        # Never extrapolate across a long passage without titles, even if
        # the same animation resumes on the other side.
        region = [p for p in keys if a <= p.time <= b]
        if all(p.color >= 12 and p.darkness < 0.35 for p in region):
            parts.append(Part(a, b, "card"))
    return parts


def portrait(p: Page) -> bool:
    return p.color >= 15 and p.high >= 100 and p.darkness < 0.55


def slideshow(samples: list[Page]) -> Part | None:
    # A cast montage alternates held frames with brief, sharp transitions.
    # Require both cuts and reject interrupted or undersampled sequences.
    if not samples or not samples[0].blank:
        return None
    start = next((i for i, p in enumerate(samples) if portrait(p)), None)
    if start is None:
        return None
    stop = next((i for i in range(start, len(samples)) if not portrait(samples[i])), None)
    if stop is None or samples[stop].change < 10:
        return None
    pages = samples[start:stop]
    duration = pages[-1].time - pages[0].time
    if duration < 12 or any(b.time - a.time > 0.15 for a, b in pairwise(samples[: stop + 1])):
        return None
    held = 0.0
    cards = 0
    since = pages[0].time
    for a, b in pairwise(pages):
        if b.change > 1:
            since = b.time
        else:
            held += b.time - a.time
            if a.time - since < 1 <= b.time - since:
                cards += 1
    if cards < 4 or held < duration * 0.6:
        return None
    return Part(pages[0].time, pages[-1].time, "card")


async def preceding(reader: Reader, keys: list[Page], roll: Part) -> list[Part]:
    prior = [p for p in keys if roll.start - 240 <= p.time < roll.start]
    parts = animated(prior)
    if parts:
        confirmed = []
        for part in parts:
            # Keyframes can hide a live-action insert. Veto a return to
            # muted or dark footage anywhere inside the proposed skip.
            frames = await reader.detail(part.start, min(part.end + 8, roll.start), 480)
            inside = [f for f in frames if f.time <= part.end]
            if (
                inside
                and frames[0].time - part.start <= 0.15
                and part.end - inside[-1].time <= 0.15
                and all(b.time - a.time <= 0.15 for a, b in pairwise(inside))
                # The palette may briefly turn grey on a solid title field.
                and all((f.color >= 8 or (f.low >= 45 and f.high - f.low <= 8)) and f.darkness < 0.5 for f in inside)
            ):
                # A keyframe often marks the first frame of the final
                # card. Follow only the same flat background until its cut.
                last = inside[-1]
                for f in frames[len(inside) :]:
                    if (
                        f.time - part.end > 0.15
                        or f.high - f.low > 20
                        or f.color < 40
                        or abs(f.low - last.low) > 8
                        or f.peak - f.high < 40
                    ):
                        break
                    part.end = f.time
                confirmed.append(part)
        return confirmed
    # Limit the dense pass to a single candidate bracketed by a blackout
    # and a return to a different shot. Keep that shot entirely playable.
    for i in reversed(range(len(prior) - 3)):
        if not prior[i].blank or not all(portrait(p) for p in prior[i + 1 : i + 4]):
            continue
        end = next((p for p in prior[i + 4 :] if not portrait(p)), None)
        if end and 12 <= end.time - prior[i].time <= 65:
            samples = await reader.detail(prior[i].time, end.time, 480)
            part = slideshow(samples)
            return [part] if part else []
    return []


def ink_on_black(p: Page) -> bool:
    return p.darkness >= 0.90 and p.high <= 24 and p.high - p.low <= 3 and p.color <= 2


def uninterrupted(frames: list[Page], start: float, end: float) -> bool:
    """A missing interval can hide a cut back to live action."""
    return (
        bool(frames)
        and frames[0].time - start <= 0.15
        and end - frames[-1].time <= 0.15
        and all(0 < b.time - a.time <= 0.15 for a, b in pairwise(frames))
        and all(ink_on_black(p) for p in frames)
    )


async def extend(reader: Reader, keys: list[Page], parts: list[Part]) -> None:
    first, last = parts[0], parts[-1]
    if first.source == "black":
        # Individual names can alternate with pure black for many seconds.
        # Require a blank lead-in, lettering and an unbroken flat background.
        start = None
        lettering = False
        for p in reversed(keys):
            if p.time >= first.start:
                continue
            if first.start - p.time > 90 or not ink_on_black(p):
                break
            if p.blank and lettering:
                start = p.time
            elif p.rows and p.peak >= 80:
                lettering = True
        if start is not None and first.start - start >= 5:
            # Both CUDA and CPU count text rows only at width 960.
            frames = await reader.detail(start, first.start, 960)
            if uninterrupted(frames, start, first.start) and sum(p.rows > 0 for p in frames) >= 12:
                first.start = start
    # Legal cards and trailing black may continue beyond the last dense text.
    # A single non-title frame vetoes extending the skip to the end.
    if (
        last.source == "black"
        and 0.5 <= reader.duration - last.end <= 30
        and all(ink_on_black(p) for p in keys if p.time > last.end)
    ):
        frames = await reader.detail(last.end, reader.duration, 480)
        if uninterrupted(frames, last.end, reader.duration):
            last.end = reader.duration
