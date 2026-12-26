# SPDX-License-Identifier: GPL-3.0-only
# Python port of Intro Skipper (contributors), modified for Ferelix, 2026-12-24.
"""V14 keyframe scenes, interval support, title cards and cut selection."""

from typing import NamedTuple

from . import rolls
from .rolls import Part


class Scene(NamedTuple):
    first: int
    last: int
    start: float
    end: float


def runs(indices, pages):
    block = []
    for i in indices:
        if block and pages[i].time - pages[block[-1]].time > 20:
            yield block
            block = []
        block.append(i)
    if block:
        yield block


def supported(raw, intervals, pages, minimum):
    groups = {}
    for scene in raw:
        matches = [(a, b) for a, b in intervals if a <= scene.end and b >= scene.start - 2]
        if matches:
            best = max(matches, key=lambda x: max(scene.end, x[1]) - x[0])
            groups.setdefault(best, []).append(scene)
    result = []
    for (start, end), blocks in groups.items():
        end = max(end, blocks[-1].end)
        if end - start < 15:
            continue
        first, last = blocks[0].first, blocks[-1].last
        indices = [i for i in range(first, last + 1) if pages[i].black >= minimum]
        result.append(
            Scene(
                next((i for i in indices if pages[i].time >= start), last),
                next((i for i in reversed(indices) if pages[i].time <= end), first),
                start,
                end,
            )
        )
    return result


async def scenes(reader, pages, minimum, transition, measured=None):
    raw = []
    dense = []
    sparse = []
    for block in runs((i for i, f in enumerate(pages) if f.black >= minimum), pages):
        a, b = block[0], block[-1]
        raw.append(Scene(a, b, pages[a].time, pages[b].time))
        if len(block) * 2 < b - a + 1:
            continue
        i = next((k for k in range(a, b + 1) if pages[k].black >= transition), a)
        scene = Scene(i, b, pages[i].time, pages[b].time)
        if scene.end - scene.start >= 15:
            count = sum(j >= i for j in block)
            (sparse if count <= 1 or scene.end - scene.start > 7.5 * (count - 1) else dense).append(scene)
    if not raw or (dense and not sparse):
        return dense
    initial = sorted(dense + sparse)
    ranges = []
    for s in initial or raw:
        start = max(reader.offset, reader.offset + s.start - 15)
        end = min(reader.duration, reader.offset + s.end + 15)
        if start >= end:
            continue
        if ranges and start <= ranges[-1][1]:
            ranges[-1][1] = max(end, ranges[-1][1])
        else:
            ranges.append([start, end])
    intervals = []
    try:
        for a, b in ranges:
            intervals.extend((x - reader.offset, y - reader.offset) for x, y in await reader.intervals(a, b, minimum))
    except OSError, ValueError, RuntimeError, TimeoutError:
        return initial
    if measured is not None:
        measured.extend((x + reader.offset, y + reader.offset) for x, y in intervals)
    backed = supported(raw, intervals, pages, minimum)
    if not initial:
        return backed
    if not backed:
        return initial
    outside = [r for r in raw if not any(r.first <= d.last and r.last >= d.first for d in dense)]
    return sorted(dense + supported(outside, intervals, pages, minimum))


def inside(time, ranges):
    return any(a - 0.01 <= time <= b + 0.01 for a, b in ranges)


def trim(scene, pages, minimum, rejected):
    black = [
        (i, f) for i, f in enumerate(pages) if f.black >= minimum and scene.start - 0.01 <= f.time <= scene.end + 0.01
    ]
    if not any(f.visual for _, f in black):
        return scene, None
    level = max(16, sorted(f.low for _, f in black if f.visual)[sum(f.visual for _, f in black) // 2])

    def dim(f):
        return f.low > level + 2 or level + 2 < f.high < level + 60

    start = min(black[0][1].time, scene.start)
    k = next((i for i, (_, f) in enumerate(black) if not f.visual or not dim(f)), len(black))
    rest = [(i, f) for i, f in black[k:] if f.visual]
    if k < len(black) and not rest:
        return scene, None
    if not rest or sum(dim(f) and 1 <= f.color < 8 and f.peak < 200 for _, f in rest) * 2 > len(rest):
        rejected.append((start, black[-1][1].time))
        return None
    if k:
        rejected.append((start, black[k - 1][1].time))
        scene = Scene(rest[0][0], scene.last, rest[0][1].time, scene.end)
    if sum(f.peak - f.low >= 60 for _, f in rest) * 2 <= len(rest):
        rejected.append((scene.start, scene.end))
        return None
    return scene, True


def card_run(pages, minimum, accepted, rejected):
    kinds = []
    for f in pages:
        if not f.visual:
            break
        black = f.black >= minimum
        card = f.high - f.low <= 8 and max(f.peak - f.high, f.low - f.floor) >= 60 and f.color < 96
        if f.floor >= 235 or (black and inside(f.time, rejected)):
            kind = 0
        elif not accepted:
            kind = int(card)
        elif (black or card) and inside(f.time, accepted):
            kind = 2
        else:
            kind = int(card and not black)
        kinds.append(kind)
    best = None
    for block in runs((i for i, k in enumerate(kinds) if k), pages):
        a, b = block[0], block[-1]
        part = kinds[a : b + 1]
        if pages[b].time - pages[a].time >= 15 and part.count(1) > 0 and part.count(1) >= part.count(0):
            best = (a, b)
    return best


async def detect(reader, pages, measured=None):
    if not pages:
        return [], []
    offset = reader.offset
    floor = min(30, sorted(f.black for f in pages)[len(pages) // 100])
    minimum = floor + 85 * (100 - floor) // 100
    transition = floor + 95 * (100 - floor) // 100
    cuts = {}

    async def cut(i):
        f = pages[i]
        if not i or not f.visual or f.change <= 2 or pages[i - 1].time >= f.time:
            return f.time
        if i not in cuts:
            start = offset + pages[i - 1].time
            end = offset + f.time
            gap = [x for x in await reader.cut(start, end) if start - 0.002 <= x.time < end - 0.002]
            cuts[i] = f.time
            if gap and gap[0].time <= start + 0.002:
                first = max((j + 1 for j, x in enumerate(gap) if f.high <= 32 and x.high > 32), default=1)
                peak = max(gap[first:], key=lambda x: x.change, default=None)
                if peak and peak.change >= 0.5 * f.change:
                    cuts[i] = peak.time - offset
        return cuts[i]

    rejected = []
    accepted = []
    parts = []
    found = await scenes(reader, pages, minimum, transition, measured)
    verified = [v for s in found if (v := trim(s, pages, minimum, rejected))]
    last = max((i for i, (_, ok) in enumerate(verified) if ok), default=-1)
    for scene, _ in [v for v in verified if v[1]] + verified[last + 1 :][::-1]:
        j = scene.last
        for f in pages[j + 1 :]:
            if not f.visual or (f.black < minimum and not (f.low <= 18 and f.color < 0.25 and f.peak - f.low >= 60)):
                break
            j += 1
        end = max(scene.end, pages[j].time)
        start = scene.start
        if end - start < 15:
            accepted.append((start, end))
            continue
        if scene.first and pages[scene.first - 1].time < start:
            start = min(start, await cut(scene.first))
        accepted.append((start, end))
        parts.append(Part(start + offset, end + offset))
        if last < 0:
            break
    if pair := card_run(pages, minimum, accepted if parts else [], rejected):
        a, b = pair
        parts.append(Part(await cut(a) + offset, pages[b].time + offset, "card"))
    if reader.movie:
        parts = rolls.refine(pages, offset, reader.duration, parts)
    return pages, parts
