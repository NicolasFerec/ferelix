"""Match displaced Chromaprint fingerprints without retaining audio."""

import struct
from collections import Counter, defaultdict
from functools import lru_cache

from app.models.segments import MediaSegment
from app.services.segments.extract import ffmpeg, probe

# libchromaprint default algorithm, 4096 samples with 2/3 overlap at 11025 Hz.
STEP = 1365 / 11025


async def available() -> bool:
    try:
        return b"fp_format" in await ffmpeg(["-h", "muxer=chromaprint"])
    except OSError, RuntimeError, TimeoutError:
        return False


def initial_window(duration: float) -> float:
    # Short sitcoms rarely need the same cold-open budget as long dramas.
    return min(duration / 2, max(240, duration * 14 / 100), 420)


async def fingerprint(path: str, seconds: float, *, start: float = 0) -> bytes:
    raw = await ffmpeg([
        *(["-ss", str(start)] if start else []),
        "-i",
        path,
        "-t",
        str(seconds),
        "-map",
        "0:a:0",
        "-vn",
        "-ac",
        "2",
        "-f",
        "chromaprint",
        "-fp_format",
        "raw",
        "pipe:1",
    ])
    if not raw or len(raw) % 4:
        raise ValueError("Invalid Chromaprint output")
    return raw


def points(raw: bytes) -> tuple[int, ...]:
    return struct.unpack(f"<{len(raw) // 4}I", raw)


def offsets(a: tuple[int, ...], b: tuple[int, ...], *, partial: bool = False) -> list[int]:
    # Silence and repetitive tones produce large, uninformative buckets.
    mask = 0xFFFF if partial else 0xFFFFFFFF
    index = defaultdict(list)
    for i, x in enumerate(a):
        index[x & mask].append(i)
    votes: Counter[int] = Counter()
    for j, x in enumerate(b):
        hits = index.get(x & mask, ())
        if len(hits) <= 4:
            for i in hits:
                votes[i - j] += 1
    return [shift for shift, count in votes.most_common(5) if count >= (10 if partial else 6)]


def runs(a: tuple[int, ...], b: tuple[int, ...], shift: int):
    start = last = -1
    hits = 0
    for i in range(max(0, shift), min(len(a), len(b) + shift)):
        if (a[i] ^ b[i - shift]).bit_count() > 6:
            continue
        if start >= 0 and i - last > 10:
            yield start, last, hits
            start = -1
        if start < 0:
            start = i
            hits = 0
        hits += 1
        last = i
    if start >= 0:
        yield start, last, hits


def aligned_runs(a: tuple[int, ...], b: tuple[int, ...], shift: int):
    # A short voice-over can interrupt the music without changing its
    # position. Do not join across edits that move the second excerpt.
    previous = None
    for start, last, hits in runs(a, b, shift):
        yield start, last, hits
        if previous:
            left, end, count = previous
            if (start - end) * STEP <= 3 and min(count, hits) * STEP >= 6 and (last - left) * STEP >= 35:
                yield left, last, count + hits
        previous = start, last, hits


def mixed_runs(a: tuple[int, ...], b: tuple[int, ...]):
    # Alternate mixes can agree on too few complete words to seed an
    # alignment. Vote on half words, then verify all 32 bits for at least
    # 24 seconds. Nearby off-beat alignments must be significantly worse.
    for shift in offsets(a, b, partial=True):
        for start, last, hits in runs(a, b, shift):
            length = last - start
            if not (24 <= length * STEP <= 180 and hits >= length * 0.70):
                continue
            if len(set(a[start:last])) < 100:
                continue

            def cost(delta: int, start=start, last=last, shift=shift):
                return sum((a[i] ^ b[i - shift + delta]).bit_count() for i in range(start + 8, last - 8))

            score = cost(0)
            if score <= (length - 16) * 5.6 and min(cost(-8), cost(8)) > score * 1.35:
                yield hits, start, last


# Revisit compares the same episode pairs as new neighbours arrive. Cache
# only the winning strict run (including misses), never the season decision.
@lru_cache(maxsize=128)
def strict_run(raw: bytes, ref: bytes) -> tuple[int, int, int] | None:
    a, b = points(raw), points(ref)
    best = None
    for shift in offsets(a, b):
        for start, last, hits in aligned_runs(a, b, shift):
            if (
                12 <= (last - start) * STEP <= 180
                and hits >= (0.75 if (last - start) * STEP >= 60 else 0.8) * (last - start)
                and len(set(a[start:last])) >= 50
            ):
                candidate = (hits, start, last)
                if best is None or candidate > best:
                    best = candidate
    return best


def match(raw: bytes, refs: list[bytes], *, mixed: bool = False) -> MediaSegment | None:
    if len(refs) < 2:
        return None
    candidates = []
    for ref in refs:
        hit = strict_run(raw, ref)
        if mixed and not hit:
            hit = max(mixed_runs(points(raw), points(ref)), default=None)
        if hit:
            candidates.append(hit)
    # Require two independent episodes agreeing on the boundaries. Use the
    # intersection, leaving the last part of the music rather than cutting story.
    best = (0, 0, 0)
    for _, start, last in candidates:
        tolerance = min(5 / STEP, (last - start) * 0.15)
        group = [(s, e) for _, s, e in candidates if abs(start - s) <= tolerance and abs(last - e) <= tolerance]
        if len(group) >= 2:
            left = max(s for s, _ in group)
            right = min(e for _, e in group)
            best = max(best, (right - left, left, right))
    length, left, right = best
    if length * STEP < 12:
        return None
    return MediaSegment(kind="intro", start_ms=round(left * STEP * 1000), end_ms=round(right * STEP * 1000))


async def chapter(path: str, limit: float) -> MediaSegment | None:
    metadata = await probe(path, "-show_entries", "chapter=start_time,end_time:chapter_tags=title")
    candidates = []
    chapters = metadata.get("chapters", [])
    for i, part in enumerate(chapters):
        name = part.get("tags", {}).get("title", "").strip().casefold().replace("\u2019", "'")
        if name == "générique" and i + 1 < len(chapters):
            following = chapters[i + 1].get("tags", {}).get("title", "").strip().casefold()
            if following == "après le générique":
                name = "intro"
        if name not in {
            "intro",
            "opening",
            "opening credits",
            "générique de début",
            "générique d'ouverture",
            "op",
        }:
            continue
        try:
            a, b = float(part["start_time"]), float(part["end_time"])
        except KeyError, TypeError, ValueError:
            continue
        if 0 <= a < b <= limit and 12 <= b - a <= 180:
            candidates.append(MediaSegment(kind="intro", start_ms=round(a * 1000), end_ms=round(b * 1000)))
    return candidates[0] if len(candidates) == 1 else None


def prefix_end(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[int, int] | None:
    # Different mixes of the same theme may share few exact hashes. Only
    # search near the start, using a fixed alignment over the first minute.
    radius = round(10 / STEP)
    block = 32
    window = block * 12
    if min(len(a), len(b)) < window + radius * 2:
        return None

    def cost(shift: int) -> int:
        return sum((a[i] ^ b[i - shift]).bit_count() for i in range(radius, radius + window, 3))

    scores = [(cost(s), s) for s in range(-radius, radius + 1)]
    score, shift = min(scores)
    # Reject low-information audio that also agrees off the beat.
    alternative = min(c for c, s in scores if abs(s - shift) > 5)
    if score > 7.5 * (window // 3) or alternative - score < max(window // 3, score * 0.25):
        return None
    start = max(0, shift)
    limit = min(len(a), len(b) + shift, round(150 / STEP))
    errors = [(a[i] ^ b[i - shift]).bit_count() for i in range(start, limit)]
    # Twelve-second windows, four-second stride. Stop on divergence.
    last = 0
    for i in range(0, len(errors) - 3 * block + 1, block):
        if sum(errors[i : i + 3 * block]) > 10 * 3 * block:
            break
        last = i + 3 * block
    while last and sum(errors[last - block : last]) > 10 * block:
        last -= block
    # An unbroken match up to the search cap may be a duplicate file.
    if last * STEP < 60 or start + last >= round(150 / STEP) - block or sum(errors[:last]) > 8 * last:
        return None
    return start, start + last


def opening(raw: bytes, refs: list[bytes]) -> MediaSegment | None:
    if len(refs) < 2:
        return None
    a = points(raw)
    hits = []
    for ref in refs[:4]:
        if hit := prefix_end(a, points(ref)):
            left, right = hit
            for other_start, other_end in hits:
                if abs(right - other_end) * STEP <= 5:
                    return MediaSegment(
                        kind="intro",
                        start_ms=round(max(left, other_start) * STEP * 1000) + 1000,
                        end_ms=round(min(right, other_end) * STEP * 1000) - 1000,
                    )
            hits.append(hit)
    return None


def match_intro(raw: bytes, refs: list[bytes]) -> MediaSegment | None:
    if hit := match(raw, refs):
        hit.automatic = True
        return hit
    if hit := opening(raw, refs):
        return hit
    if hit := match(raw, refs, mixed=True):
        hit.start_ms += 1000
        return hit
    return None
