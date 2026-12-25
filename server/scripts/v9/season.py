"""Conservative visual checks for recurring sequences in a season."""

import asyncio
import struct
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from statistics import median

from PIL import Image, ImageChops

from app.models import MediaFile
from app.models.segments import Analysis, MediaSegment
from app.services.transcoding.hardware import HardwareDevice
from scripts.v9 import audio

from . import video


async def sample(path: str, start: float, length: float, fps: int, device: HardwareDevice | None) -> bytes:
    # A peer can have a different codec, bit depth or resolution.
    if device:
        try:
            return await video.sample(path, start, length, fps, device)
        except RuntimeError, TimeoutError:
            pass
    return await video.sample(path, start, length, fps)


def frames(raw: bytes):
    for i in range(0, len(raw) - video.PIXELS + 1, video.PIXELS):
        yield Image.frombytes("L", video.SIZE, raw[i : i + video.PIXELS])


def before_card(raw: bytes, end: int) -> int:
    # Four frames/s over the final six seconds. Keep the last title card
    # when a hard cut leads to a sustained, nearly still image.
    images = list(frames(raw))
    if len(images) < 24:
        return end
    for i in range(1, 21):
        a, b = images[i - 1 : i + 1]
        if sum(ImageChops.difference(a, b).histogram()[32:]) < video.PIXELS * 0.35:
            continue
        if all(sum(ImageChops.difference(b, c).histogram()[24:]) < video.PIXELS * 0.03 for c in images[i + 1 : 24]):
            return end - 6000 + max(0, i - 2) * 250
    return end


async def refine(
    hit: MediaSegment, path: str, device: HardwareDevice | None, row: Analysis, tails: list[tuple[Analysis, Clip]]
):
    # A fingerprint covers a window of audio, so the first match can
    # precede the actual cut. Leave a second after a cold open.
    if hit.automatic and hit.start_ms >= 1000 and hit.end_ms - hit.start_ms >= 13000:
        hit.start_ms += 1000
    check_tail = hit.end_ms - hit.start_ms >= 18000
    raw = await sample(path, hit.end_ms / 1000 - 6, 14 if check_tail else 6, 4, device)
    if len(raw) < 24 * video.PIXELS:
        return []
    original = hit.end_ms
    hit.end_ms = await asyncio.to_thread(before_card, raw[: 24 * video.PIXELS], original)
    if check_tail and hit.end_ms == original:
        clip = await asyncio.to_thread(title_tail, raw, original)
        if clip:
            tails.append((row, clip))
    if hit.end_ms - hit.start_ms >= 12000:
        return [hit.model_dump()]
    return []


@dataclass
class Clip:
    start: float
    end: float
    signature: list[bytes]


def thumbnail(image: Image.Image) -> bytes:
    return image.resize((20, 12), Image.Resampling.BOX).tobytes()


def title_tail(raw: bytes, end: int) -> Clip | None:
    # The audio match may stop under the final animation. End at the first
    # sustained black frame, and compare the entire extension with peers.
    images = list(frames(raw))
    for i in range(24, min(len(images) - 1, 53)):
        if any(sum(im.histogram()[26:]) >= 12 for im in images[i : i + 2]):
            continue
        if i == 24:
            return None
        signature = [thumbnail(im) for im in images[max(0, i - 32) : i]]
        return Clip(end / 1000 + (i - 24 - len(signature)) / 4, end / 1000 + (i - 24) / 4, signature)
    return None


def matching_tail(a: Clip, b: Clip) -> bool:
    # Compare backwards from black so different audio mixes can stop at
    # different points. Reject static or featureless matches.
    pairs = list(zip(reversed(a.signature), reversed(b.signature), strict=False))
    if len(pairs) < 24:
        return False
    changes = matches = 0
    for i, (x, y) in enumerate(pairs):
        energy = sum(x) + sum(y)
        error = sum(abs(m - n) for m, n in zip(x, y, strict=True))
        if energy > 4 * len(x) and error <= 0.24 * energy:
            matches += 1
        elif error > 0.35 * energy and (i >= 2 or energy > 16 * len(x)):
            # Either sample can land one frame before a cut. Both images
            # must exist in the other sequence, even on a static title.
            nearby = pairs[max(0, i - 1) : i + 2]
            for side, frame in enumerate((y, x)):
                if not any(
                    sum(abs(m - n) for m, n in zip(frame, pair[side], strict=True))
                    <= 0.15 * (sum(frame) + sum(pair[side]))
                    for pair in nearby
                ):
                    return False
        if i and sum(abs(m - n) for m, n in zip(x, pairs[i - 1][0], strict=True)) > 2 * len(x):
            changes += 1
    return matches >= 0.75 * len(pairs) and changes >= 3


async def confirm_tails(
    tails: list[tuple[Analysis, Clip]],
    refs: list[Analysis],
    sources: dict[int, MediaFile],
    device: HardwareDevice | None,
) -> None:
    if not tails:
        return
    # An episode added later can still use the previously resolved ones.
    # Previous markers (including explicit chapters) are never rewritten.
    candidates = [(r.episode, c) for r, c in tails]
    seen = {ep for ep, _ in candidates}
    for ref in refs:
        if len(seen) >= 3:
            break
        if not ref.segments or ref.episode in seen:
            continue
        seen.add(ref.episode)
        end = ref.segments[0]["end_ms"] - 1000
        if end - ref.segments[0]["start_ms"] < 17000:
            continue
        try:
            raw = await sample(sources[ref.file_id].file_path, end / 1000 - 6, 14, 4, device)
        except RuntimeError, TimeoutError, OSError:
            continue
        if clip := await asyncio.to_thread(title_tail, raw, end):
            candidates.append((ref.episode, clip))
    for row, clip in tails:
        peers = {ep for ep, other in candidates if ep != row.episode and matching_tail(clip, other)}
        if len(peers) >= 2:
            row.segments = [dict(row.segments[0], end_ms=round(clip.end * 1000), automatic=False)]


def titles(raw: bytes, start: float, fps: int = 4) -> list[Clip]:
    # Require an animated title on black, bounded on both
    # sides by black. Never extend the interval into a neighbouring shot.
    images = list(frames(raw))
    ink = [sum(im.histogram()[26:]) for im in images]
    result = []
    blanks = [i for i, n in enumerate(ink) if n < 12]
    for a, b in pairwise(blanks):
        if not 5.5 * fps <= b - a <= 20 * fps:
            continue
        visible = images[a + 1 : b]
        if sum(video.centered_lettering(im) for im in visible) < 3 * fps:
            continue
        counts = ink[a + 1 : b]
        if max(counts) > video.PIXELS * 0.45 or max(counts) < 3 * sorted(counts)[len(counts) // 3]:
            continue
        left, right = a, b
        while left > 0 and left > a - 2.5 * fps and ink[left - 1] < 12:
            left -= 1
        while right + 1 < len(ink) and right < b + 2.5 * fps and ink[right + 1] < 12:
            right += 1
        result.append(Clip(start + left / fps, start + right / fps, [thumbnail(im) for im in visible]))
    return result


def same_title(a: Clip, b: Clip) -> bool:
    x, y = a.signature, b.signature
    if abs(len(x) - len(y)) > 2:
        return False
    for shift in range(-2, 3):
        pairs = list(zip(x[max(0, shift) :], y[max(0, -shift) :], strict=False))
        # Give each instant one vote. A fast zoom can change most of the
        # pixels in its final frames for a sub-frame timing difference.
        votes = 0
        for u, v in pairs:
            energy = sum(u) + sum(v)
            error = sum(abs(m - n) for m, n in zip(u, v, strict=True))
            if energy and error < 0.24 * energy:
                votes += 1
        if votes >= len(pairs) * 0.75:
            return True
    return False


async def candidates(file: MediaFile, device: HardwareDevice | None) -> list[Clip]:
    limit = audio.initial_window(file.duration or 0)
    keys = await video.keyframes(file.file_path, 0, limit)
    clips = []
    # Long dark scenes can contain many nearly black keyframes. Rank
    # isolated title candidates first and decode each neighbourhood once.
    times = [k.time for k in keys if k.title]
    ranked = sorted(times, key=lambda t: (sum(abs(t - other) < 20 for other in times), -t))
    sampled = []
    for time in ranked:
        if any(abs(time - other) < 9 for other in sampled):
            continue
        sampled.append(time)
        start = max(0, time - 17)
        raw = await sample(file.file_path, start, min(32, limit - start), 4, device)
        clips.extend(await asyncio.to_thread(titles, raw, start))
        if clips or len(sampled) >= 2:
            break
    return clips


async def short_intro(rows: list[Analysis], sources: dict[int, MediaFile], device: HardwareDevice | None):
    unique = {
        r.episode: r for r in rows if not r.segments or r.segments[0]["end_ms"] - r.segments[0]["start_ms"] <= 26000
    }
    if len(unique) < 3:
        return
    matches = []
    for row in list(unique.values())[:3]:
        source = sources[row.file_id]
        if row.segments:
            segment = row.segments[0]
            start = max(0, segment["start_ms"] / 1000 - 1)
            raw = await sample(source.file_path, start, segment["end_ms"] / 1000 - start + 1, 4, device)
            clips = await asyncio.to_thread(titles, raw, start)
        else:
            clips = await candidates(source, device)
        if not clips:
            return
        matches.append((row, clips))
    for clip in matches[0][1]:
        group = [next((c for c in options if same_title(clip, c)), None) for _, options in matches]
        if all(group):
            for (row, _), c in zip(matches, group, strict=True):
                if c and not row.segments:
                    row.segments = [
                        MediaSegment(
                            kind="intro", start_ms=round(c.start * 1000), end_ms=round(c.end * 1000)
                        ).model_dump()
                    ]
            return


def texture(image: Image.Image) -> bool:
    # Thin, bright strokes against a textured background. Suppress the
    # low frequencies before counting edges and ignore the subtitle band.
    local = image.resize((40, 23), Image.Resampling.BOX).resize(image.size)
    mask = ImageChops.subtract(image, local).point([0] * 55 + [255] * 201)
    strokes = mask.crop((0, 0, 320, 140)).tobytes().count(b"\x00\xff")
    return 180 <= mask.histogram()[255] <= 6000 and strokes >= 100


def recurring_end(raw: bytes, start: float) -> Clip | None:
    images = list(frames(raw))
    if len(images) < 40 or sum(map(texture, images)) < len(images) * 0.55:
        return None
    # A stationary logo or a frozen frame is not a sequence of credits.
    changes = sum(sum(ImageChops.difference(a, b).histogram()[32:]) > 100 for a, b in pairwise(images))
    if changes < 3:
        return None
    return Clip(start, start + len(images) / 2, [thumbnail(im) for im in images])


def shared_end(a: Clip, b: Clip) -> bool:
    # Allow for quantisation of the audio offset. Require agreement
    # throughout the block, not just over a final studio logo.
    if abs(a.end - a.start - b.end + b.start) > 5:
        return False
    for i, frame in enumerate(a.signature):
        peers = b.signature[max(0, i - 2) : i + 3]
        if not any(sum(abs(m - n) for m, n in zip(frame, other, strict=True)) < len(frame) * 18 for other in peers):
            return False
    return True


# Keep only timestamps and 96-bit luminance hashes for cross-episode lookup.
_POINT = struct.Struct("<I12s")


def pack_tail(keys: list[video.Preview]) -> bytes:
    return b"".join(_POINT.pack(round(k.time * 1000), k.signature.to_bytes(12)) for k in keys if k.signature)


def align_tail(raw: bytes, other: bytes) -> tuple[float, float, float] | None:
    def unpack(data: bytes):
        return [(ms / 1000, int.from_bytes(bits)) for ms, bits in _POINT.iter_unpack(data)]

    peers = unpack(other)
    votes: dict[int, list[tuple[float, float, int]]] = defaultdict(list)
    for t, bits in unpack(raw):
        for s, peer in peers:
            if (bits ^ peer).bit_count() <= 9:
                votes[round(s - t)].append((t, s - t, bits))
    # Repeated still frames and channel logos cannot establish alignment.
    for bucket in sorted(votes.values(), key=len, reverse=True):
        if len(bucket) < 4:
            break
        offset = median(v[1] for v in bucket)
        anchors = []
        for t, delta, bits in bucket:
            if abs(delta - offset) > 0.35 or (anchors and t - anchors[-1][0] < 1):
                continue
            if not anchors or (bits ^ anchors[-1][1]).bit_count() >= 8:
                anchors.append((t, bits))
        if len(anchors) >= 4 and anchors[-1][0] - anchors[0][0] >= 22:
            return anchors[0][0], anchors[-1][0], offset
    return None


async def ending(
    row: Analysis,
    file: MediaFile,
    refs: list[Analysis],
    sources: dict[int, MediaFile],
    device: HardwareDevice | None,
    tail: list[video.Preview],
):
    if row.segments or (file.duration or 0) < 100:
        return
    signature = pack_tail(tail)
    row.fingerprint = signature
    unique = {r.episode: r for r in refs if r.fingerprint and r.episode != row.episode}
    if len(unique) < 2:
        return
    peers = []
    for ref in unique.values():
        alignment = await asyncio.to_thread(align_tail, signature, ref.fingerprint or b"")
        if alignment:
            peers.append((ref, alignment))
        if len(peers) == 2:
            break
    if len(peers) < 2:
        return
    left = max(a for _, (a, _, _) in peers)
    right = min(b for _, (_, b, _) in peers)
    if right - left < 22:
        return
    rows = [(row, file, 0.0), *((ref, sources[ref.file_id], offset) for ref, (_, _, offset) in peers)]
    clips = []
    for _, source, offset in rows:
        stop = right + offset
        duration = source.duration or 0
        if left + offset < 0 or not duration - 60 <= stop <= duration:
            return
        raw = await sample(source.file_path, left + offset, right - left, 2, device)
        if abs(len(raw) / video.PIXELS - (right - left) * 2) > 1:
            return
        clip = await asyncio.to_thread(recurring_end, raw, left + offset)
        if not clip:
            return
        clips.append(clip)
    if all(shared_end(clips[0], peer) and shared_end(peer, clips[0]) for peer in clips[1:]):
        for (target, _, _), c in zip(rows, clips, strict=True):
            if not target.segments:
                target.segments = [
                    MediaSegment(
                        kind="credits", start_ms=round(c.start * 1000), end_ms=round(c.end * 1000)
                    ).model_dump()
                ]
