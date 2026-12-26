"""Visual-only credits detector. Timestamps are relative to the file, never to a clip."""

import asyncio
import itertools
import re
from dataclasses import dataclass
from functools import lru_cache
from time import monotonic
from typing import cast

from PIL import Image, ImageChops

from app.models.segments import MediaSegment
from app.services.segments.extract import ffmpeg, probe, video_end
from app.services.transcoding.hardware import HardwareDevice

SIZE = (320, 180)
PIXELS = 320 * 180
MIN_SECONDS = 12
SCAN_FPS = 8
CALIBRATION_SECONDS = 16
# Cache the winner by physical device, codec and resolution class.
calibration: dict[tuple[str, str, int], tuple[float, bool]] = {}


def hardware(device: HardwareDevice | None) -> tuple[list[str], str]:
    if device:
        if device.type == "nvidia":
            return [
                "-hwaccel",
                "cuda",
                "-hwaccel_device",
                str(device.index or 0),
                "-hwaccel_output_format",
                "cuda",
            ], "scale_cuda=320:180:format=nv12,hwdownload,format=nv12"
        if device.type in ("qsv", "vaapi") and device.path and device.path.startswith("/dev/"):
            return [
                "-hwaccel",
                "vaapi",
                "-hwaccel_device",
                device.path,
                "-hwaccel_output_format",
                "vaapi",
            ], "scale_vaapi=w=320:h=180:format=nv12,hwdownload,format=nv12"
        if device.type in ("qsv", "amf"):
            return ["-hwaccel", "d3d11va", "-hwaccel_device", str(device.index or 0)], "scale=320:180"
    return [], "scale=320:180:flags=fast_bilinear"


async def sample(path: str, start: float, length: float, fps: int, device: HardwareDevice | None = None) -> bytes:
    opts, scale = hardware(device)
    return await ffmpeg([
        *opts,
        *(["-xerror"] if opts else []),
        "-ss",
        str(start),
        "-i",
        path,
        "-t",
        str(length),
        "-an",
        "-sn",
        "-map",
        "0:V:0",
        "-vf",
        f"fps={fps},{scale},format=gray",
        "-f",
        "rawvideo",
        "pipe:1",
    ])


@dataclass(frozen=True)
class Preview:
    time: float
    candidate: bool
    lettering: bool
    title: bool = False
    dark: bool = False
    signature: int = 0


def visual_hash(image: Image.Image) -> int:
    # Exclude fades and flat cards. The coarse luminance pattern is used
    # only to align candidate windows, never to authorize a skip.
    pixels = image.resize((12, 8), Image.Resampling.BOX).tobytes()
    mean = sum(pixels) // len(pixels)
    if sum(abs(v - mean) for v in pixels) < 14 * len(pixels):
        return 0
    return sum(1 << i for i, v in enumerate(pixels) if v > mean)


def previews(raw: bytes, log: bytes, start: float) -> list[Preview]:
    # The HEVC decoder can emit keyframes out of presentation order.
    # Pair each frame with its own PTS before sorting.
    stamps = re.findall(
        rb"^\[Parsed_showinfo_[^\n]+?\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([\d.eE+-]+)", log, re.MULTILINE
    )
    if len(stamps) * PIXELS != len(raw) or len(stamps) >= 900:
        return []
    out = []
    for i, stamp in enumerate(stamps):
        image = Image.frombytes("L", SIZE, raw[i * PIXELS : (i + 1) * PIXELS])
        time = start + float(stamp)
        hist = image.histogram()
        bg = hist.index(max(hist))
        flat = sum(hist[max(0, bg - 10) : bg + 11]) / PIXELS
        page = features(image, None, time)
        lettering = page.text and bg <= 12 and flat >= 0.89 and sum(hist[56:]) >= 200
        candidate = page.text or (flat >= 0.78 and sum(hist[bg + 48 :]) >= 50)
        title = bg <= 12 and flat >= 0.70 and sum(hist[26:]) >= 300
        out.append(
            Preview(
                time,
                candidate,
                lettering,
                title,
                dark=bg <= 12 and flat >= 0.88 and sum(hist[80:]) < 36,
                signature=visual_hash(image),
            )
        )
    return sorted(out, key=lambda p: p.time)


async def keyframes(path: str, start: float, length: float) -> list[Preview]:
    messages: list[bytes] = []
    raw = await ffmpeg(
        [
            "-hide_banner",
            "-nostats",
            "-skip_frame",
            "nokey",
            "-ss",
            str(start),
            "-i",
            path,
            "-an",
            "-sn",
            "-map",
            "0:V:0",
            "-vf",
            # Trim before showinfo. Output -t logs an extra timestamp for
            # the first frame outside the requested window.
            f"trim=end={length:.6f},select=key,scale=320:180:flags=fast_bilinear,format=gray,showinfo=checksum=0",
            "-fps_mode",
            "passthrough",
            "-frames:v",
            "900",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        diagnostics=messages,
    )
    return await asyncio.to_thread(previews, raw, b"".join(messages), start)


def windows(frames: list[tuple[float, bool]], start: float, end: float):
    # A gap large enough to hide a whole block needs inspection, but it
    # tells us nothing about the rest of the film. Keep the two intervals
    # adjacent to every plausible keyframe, including the leading/trailing GOP.
    if not frames or end - start <= MIN_SECONDS:
        return [(start, end)]
    spans: list[tuple[float, float]] = []
    points = [(start, False), *((t, candidate) for t, candidate in frames if start <= t <= end), (end, False)]
    for (a, left), (b, right) in itertools.pairwise(points):
        if not (left or right or b - a >= MIN_SECONDS):
            continue
        lo = max(start, min(a, b - 5))
        hi = min(end, max(b, a + 5))
        if spans and lo <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(hi, spans[-1][1]))
        else:
            spans.append((lo, hi))
    return [(lo, hi) for lo, hi in spans if hi - lo >= MIN_SECONDS]


@dataclass
class Page:
    time: float
    text: bool
    motion: bool
    cut: bool
    blank: bool = False
    stable: bool = False
    centered: bool = False
    entering: bool = False
    fade: bool = False


@lru_cache(maxsize=256)
def ink_mask(bg: int) -> list[int]:
    return [255 if abs(i - bg) > 55 else 0 for i in range(256)]


def vertical_shift(rows: bytes, previous: bytes) -> int:
    # Batch the same 59 absolute-difference comparisons in one Pillow
    # operation. Keep integer sums and the first minimum on ties.
    shape = (120, 59)
    current = Image.frombytes("L", shape, rows[:120] * 59)
    offsets = Image.frombytes("L", shape, b"".join(previous[d : d + 120] for d in range(1, 60)))
    distances = ImageChops.difference(current, offsets).tobytes()
    return 1 + min(range(59), key=lambda i: sum(distances[i * 120 : (i + 1) * 120]))


def features(image: Image.Image, previous: Image.Image | None, time: float) -> Page:
    hist = image.histogram()
    bg = hist.index(max(hist))
    flat = sum(hist[max(0, bg - 10) : bg + 11]) / PIXELS
    # Dense film rolls can cover more than 14% of a black screen. Require
    # many separated lines and many individual strokes in that case.
    crowded = flat < 0.86
    if crowded and (bg > 12 or flat < 0.70):
        return Page(time, False, False, False)
    ink = PIXELS - sum(hist[max(0, bg - 55) : bg + 56])
    if ink < 36:
        return Page(time, False, False, False, blank=bg < 12 and sum(hist[26:]) == 0)
    mask = image.point(ink_mask(bg))
    rows = mask.resize((1, 180), Image.Resampling.BOX).tobytes()
    # Distributed short strokes separated by whitespace, not a single logo.
    bands = sum(a < 4 <= b for a, b in itertools.pairwise(rows))
    # Sparse title cards still have several distinct strokes on one line.
    # A few distant lights on a dark background do not qualify.
    dense = 100 < ink < PIXELS * 0.13 and bands >= 2 and max(rows) < 170
    if crowded:
        line = mask.crop((0, rows.index(max(rows)), 320, rows.index(max(rows)) + 1)).tobytes()
        dense = bands >= 6 and ink < PIXELS * 0.23 and max(rows) < 170 and line.count(b"\x00\xff") >= 10
    sparse = False
    if flat >= 0.96 and 1 <= bands <= 5 and 10 <= max(rows) < 150:
        y = rows.index(max(rows))
        line = mask.crop((0, y, 320, y + 1)).tobytes()
        sparse = line.count(b"\x00\xff") >= 6 and line.rfind(b"\xff") - line.find(b"\xff") >= 22
    text = dense or sparse
    if not text or previous is None:
        return Page(time, text, False, False)
    diff = ImageChops.difference(image, previous)
    changed = sum(diff.histogram()[40:])
    motion = False
    if changed > ink * 0.45:
        # A roll carries the same lettering upwards. Estimate the translation
        # on row projections, verify it against the actual pixels.
        old = previous.point(ink_mask(bg)).resize((1, 180), Image.Resampling.BOX)
        shift = vertical_shift(rows, old.tobytes())
        aligned = ImageChops.difference(image.crop((0, 0, 320, 180 - shift)), previous.crop((0, shift, 320, 180)))
        motion = sum(aligned.histogram()[40:]) < changed * 0.55
    return Page(time, text, motion, changed > ink * 0.65, stable=changed < ink * 0.12)


def centered_lettering(image: Image.Image) -> bool:
    # Film title cards may fade or stretch sideways. Refuse even a small
    # foreground outside the central band, including dark live action.
    mask = image.point([0] * 26 + [255] * 230)
    box = mask.getbbox()
    if not box:
        return False
    x, y, r, b = box
    return (
        y >= 36
        and b <= 144
        and abs(y + b - 180) <= 32
        and abs(x + r - 320) <= 48
        and r - x >= 20
        and b - y >= 3
        and mask.histogram()[255] < PIXELS * 0.18
    )


def pages(raw: bytes, start: float, fps: int, movie: bool = False) -> list[Page]:
    out = []
    prev = None
    fades = []
    for i in range(len(raw) // PIXELS):
        image = Image.frombytes("L", SIZE, raw[i * PIXELS : (i + 1) * PIXELS])
        page = features(image, prev, start + i / fps)
        if not page.blank:
            page.centered = (movie or (page.text and not page.motion)) and centered_lettering(image)
            if not page.centered and not page.text:
                if 26 <= cast("int", image.getextrema()[1]) <= 64:
                    fades.append(i)
                elif movie and out and out[-1].blank:
                    # Only the bottom scan line may show the first strokes
                    # of a roll emerging from black.
                    mask = image.point([0] * 26 + [255] * 230)
                    box = mask.getbbox()
                    if box and box[1] == SIZE[1] - 1 and abs(box[0] + box[2] - SIZE[0]) <= 48:
                        page.entering = mask.tobytes().count(b"\x00\xff") >= 6
        out.append(page)
        prev = image if page.text else None
    # In a fade the last few letters can be too dim to locate the title.
    # Require every visible pixel to belong to a nearby brighter card.
    for i in fades:
        dim = Image.frombytes("L", SIZE, raw[i * PIXELS : (i + 1) * PIXELS])
        for j in range(max(0, i - fps // 2), min(len(out), i + fps // 2 + 1)):
            if not out[j].text or (movie and not out[j].centered):
                continue
            card = Image.frombytes("L", SIZE, raw[j * PIXELS : (j + 1) * PIXELS])
            if cast("int", ImageChops.subtract(dim, card).getextrema()[1]) < (12 if movie else 16):
                out[i].centered = movie
                out[i].fade = not movie
                break
    return out


def blocks(samples: list[Page], fps: int = 2) -> list[tuple[float, float]]:
    result = []
    group: list[Page] = []
    gap = black = 0
    for p in [*samples, Page(0, False, False, False)]:
        # A fade has already been matched pixel by pixel to a nearby
        # title. Keep the same black-frame budget on either side of it.
        if (p.blank or p.fade) and group and gap < fps and black + int(p.blank) <= 0.75 * fps:
            gap += 1
            black += int(p.blank)
            continue
        if p.text:
            group.append(p)
            gap = black = 0
            continue
        if len(group) >= MIN_SECONDS * fps:
            rolling = sum(x.motion for x in group) >= len(group) * 0.45
            # Require several distinct, stationary cards, not flickering lights.
            cuts = [x.time for x in group if x.cut and not x.motion]
            changes = sum(b - a >= 0.75 for a, b in itertools.pairwise(cuts))
            cards = changes >= 1 and sum(x.stable for x in group) >= len(group) * 0.7
            if rolling or cards:
                result.append((group[0].time, group[-1].time + 1 / fps))
        group = []
        gap = black = 0
    return result


def episode_blocks(samples: list[Page], fps: int) -> list[tuple[float, float]]:
    # A standalone producer card can precede the confirmed credits by a
    # few seconds of black. Only fades verified against the lettering are allowed.
    result = []
    for left, right in blocks(samples, fps):
        i = next(i for i, p in enumerate(samples) if p.time == left)
        end = i
        while end and samples[end - 1].blank:
            end -= 1
        if 0.75 * fps < i - end <= 3 * fps:
            while end and samples[end - 1].fade:
                end -= 1
            start = end
            while start and samples[start - 1].centered and samples[start - 1].text:
                start -= 1
            card = samples[start:end]
            while start and samples[start - 1].fade:
                start -= 1
            if (
                2 * fps <= len(card) <= 5 * fps
                and start
                and samples[start - 1].blank
                and sum(p.stable for p in card) >= 0.75 * len(card)
                and abs(left - samples[start].time - (i - start) / fps) < 0.01
            ):
                left = card[0].time
        result.append((left, right))
    return result


def film_cards(samples: list[Page], fps: int) -> list[tuple[float, float]]:
    # Count distinct appearances of stationary lettering separated by fades
    # or graphic transitions. Never bridge unidentified, non-black frames.
    result = []
    left = last = None
    runs = steady = 0
    previous_card = -10.0
    for p in [*samples, Page(0, False, False, False)]:
        if p.centered and p.text:
            if left is None:
                left = p.time
            last = p.time
            steady = steady + 1 if p.stable else 0
            if steady == fps // 4 and p.time - previous_card >= 2:
                previous_card = p.time
                runs += 1
            continue
        steady = 0
        if last is not None and (p.blank or p.centered) and p.time - last <= 2.25:
            continue
        if left is not None and last is not None and last + 1 / fps - left >= MIN_SECONDS and runs >= 3:
            result.append((left, last + 1 / fps))
        left = last = None
        runs = 0
    return result


def film_blocks(samples: list[Page], fps: int) -> list[tuple[float, float]]:
    intervals = blocks(samples, fps) + film_cards(samples, fps)
    merged: list[tuple[float, float]] = []
    for a, b in sorted(intervals):
        if merged and 0 < a - merged[-1][1] <= 5:
            # Verify timestamps too: a short chunk must never hide an
            # unobserved picture between two independently proven blocks.
            end = merged[-1][1]
            gap = [p for p in samples if end <= p.time < a]
            complete = (
                bool(gap)
                and abs(len(gap) / fps - (a - end)) < 0.001
                and all(abs(p.time - end - i / fps) < 0.001 for i, p in enumerate(gap))
            )
            if complete:
                entry = (
                    a - end <= 2.25
                    and len(gap) >= 2
                    and gap[-1].entering
                    and all(p.blank or p.centered for p in gap[:-1])
                    and sum(p.motion for p in samples if a <= p.time < b) >= (b - a) * fps * 0.45
                )
                black = a - end <= 2.25 and all(p.blank for p in gap)
                card = (
                    all(p.blank or (p.centered and p.text) for p in gap)
                    and sum(p.stable and p.text for p in gap) >= 2 * fps
                    and sum(p.blank for p in gap) <= 2 * fps
                )
                if entry or black or card:
                    a = end
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


async def choose(path: str, start: float, device: HardwareDevice | None, codec: str, height: int):
    if not device or (codec and device.decoders and codec not in device.decoders):
        return None
    key = (device.id, codec, height)
    cached = calibration.get(key)
    if cached is None or monotonic() - cached[0] >= 3600:

        async def measure(target: HardwareDevice | None) -> float:
            before = monotonic()
            try:
                raw = await sample(path, start, CALIBRATION_SECONDS, SCAN_FPS, target)
            except RuntimeError, TimeoutError:
                return float("inf")
            if abs(len(raw) / PIXELS - CALIBRATION_SECONDS * SCAN_FPS) > 2:
                return float("inf")
            return monotonic() - before

        # A failed hardware probe already selects CPU. Stop the software
        # trial as soon as the GPU's required 5% advantage is established.
        gpu_time = await measure(device)
        faster = False
        if gpu_time < float("inf"):
            try:
                async with asyncio.timeout(gpu_time / 0.95):
                    faster = gpu_time < await measure(None) * 0.95
            except TimeoutError:
                faster = True
        calibration[key] = (monotonic(), faster)
    return device if calibration[key][1] else None


class IncompleteSample(ValueError):
    """No complete software sample. Retrying the whole GPU job cannot help."""


async def scan(path: str, start: float, end: float, fps: int, device: HardwareDevice | None, movie: bool = False):
    out: list[Page] = []
    pending = None
    try:
        # Overlap the next decode with CPU image analysis. At most one
        # subprocess and one page worker per queue slot, in timestamp order.
        while start < end - 0.05:
            length = min(60, end - start)
            raw = await sample(path, start, length, fps, device)
            if device and (len(raw) % PIXELS or abs(len(raw) / PIXELS - length * fps) > 2):
                # Retry only the affected chunk. Previously a short final
                # chunk triggered a CPU decode of the entire credits window.
                device = None
                raw = await sample(path, start, length, fps, device)
            if len(raw) % PIXELS or abs(len(raw) / PIXELS - length * fps) > 2:
                raise IncompleteSample(
                    f"At {start:.3f}s expected {length * fps:.1f} frames, got {len(raw) / PIXELS:.2f}"
                )
            if pending is not None:
                out.extend(await pending)
            pending = asyncio.create_task(asyncio.to_thread(pages, raw, start, fps, movie))
            del raw
            start += length
        if pending is not None:
            out.extend(await pending)
    finally:
        if pending is not None:
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
    return out


async def plan(
    path: str, duration: float, movie: bool, tail: list[Preview] | None = None
) -> list[tuple[float, float, list[Preview]]]:
    duration = await video_end(path, duration)
    length = min(duration * 0.30, 720 if movie else 120)
    start = duration - length
    keys = await keyframes(path, start, length)
    # Back up when the opening GOP is already showing titles. Keep searching
    # the original five-minute window if there is no convincing terminal run.
    if not movie and start > duration * 0.7 and (not keys or sum(k.candidate for k in keys) < 3):
        earlier = max(duration * 0.7, duration - 300)
        extra = await keyframes(path, earlier, start - earlier)
        keys = [k for k in extra if k.time < start] + keys if extra and keys else []
        start = earlier
    while keys and any(k.candidate for k in keys if k.time < start + 12) and start > duration * 0.5:
        earlier = max(duration * 0.5, start - 120)
        extra = await keyframes(path, earlier, start - earlier)
        if not extra:
            return [(earlier, duration, [])]
        # Only follow the run touching the original window. An isolated
        # dark shot earlier in the extension must not trigger another seek.
        prefix = [k for k in extra if k.time < start]
        # A keyframe can land precisely in the fade between two title
        # cards. Look past a single dark frame backed by another candidate.
        # This widens decoding only; dense verification still sees every gap.
        stop = next(
            (
                i
                for i in reversed(range(len(prefix)))
                if not prefix[i].candidate and not (not movie and prefix[i].dark and i > 0 and prefix[i - 1].candidate)
            ),
            None,
        )
        if stop is not None:
            keys = prefix[stop:] + keys
            start = prefix[stop].time
            break
        keys = prefix + keys
        start = earlier
    if tail is not None and not movie:
        tail.extend(k for k in keys if k.signature and duration - 180 <= k.time < duration)
    flags = [(k.time, k.candidate) for k in keys]
    if not movie:
        # Encoders often place every random-access frame in the black
        # transition between cards. These runs warrant a dense check only.
        for dark, group in itertools.groupby(keys, key=lambda k: k.dark or k.candidate):
            if not dark:
                continue
            run = list(group)
            if len(run) >= 3 and run[-1].time - run[0].time >= MIN_SECONDS:
                flags.extend((k.time, True) for k in run if k.dark and not k.candidate)
        flags = sorted(dict(flags).items())
    spans = windows(flags, start, duration)
    return [(a, b, [k for k in keys if a <= k.time <= b]) for a, b in spans]


def uniform_run(keys: list[Preview]) -> tuple[float, float] | None:
    # Only a single, uninterrupted train of black-background lettering
    # qualifies. A missing keyframe or a different image vetoes the shortcut.
    strong = [i for i, k in enumerate(keys) if k.lettering]
    if len(strong) < 7 or strong[-1] - strong[0] + 1 != len(strong):
        return None
    run = keys[strong[0] : strong[-1] + 1]
    if run[-1].time - run[0].time < 45 or any(not 0 < b.time - a.time <= 7 for a, b in itertools.pairwise(run)):
        return None
    return run[0].time, run[-1].time


async def continuous_packets(path: str, first: float, last: float, keys: list[Preview]) -> bool:
    # Veto missing pictures, unobserved random access points and sudden
    # compressed-size spikes (a possible cut between two sampled pages).
    metadata = await probe(
        path, "-read_intervals", f"{first}%{last + 2}", "-show_entries", "format=start_time:packet=pts_time,size,flags"
    )
    try:
        offset = float(metadata.get("format", {}).get("start_time", 0))
        packets = sorted(
            (float(p["pts_time"]) - offset, int(p["size"]), "K" in p["flags"]) for p in metadata["packets"]
        )
    except KeyError, ValueError, TypeError:
        return False
    samples = []
    prev = first
    for t, size, key in packets:
        if not first <= t <= last:
            continue
        if t - prev > 0.25:
            return False
        prev = t
        if key:
            if not any(abs(p.time - t) < 0.1 for p in keys):
                return False
        else:
            samples.append(size)
    if last - prev > 0.25 or not samples:
        return False
    samples.sort()
    return samples[-1] <= 4 * samples[int(0.99 * len(samples))]


async def rolling_edges(
    path: str, a: float, b: float, keys: list[Preview], device: HardwareDevice | None
) -> MediaSegment | None:
    run = uniform_run(keys)
    if not run:
        return None
    first, last = run
    # Decode any uncertain lead-in or trailing footage too. Longer
    # sections may contain a separate block deserving its own button.
    if first - a > 45 or b - last > 45:
        return None
    if not await continuous_packets(path, first, last, keys):
        return None
    head = await scan(path, a, first + 8, SCAN_FPS, device)
    tail = await scan(path, last - 8, b, SCAN_FPS, device)
    # Verify both edges at playback sampling density. Reject static cards,
    # dark scenes, and a return to the story inside either verification band.
    for band in ([p for p in head if p.time >= first], [p for p in tail if p.time < last]):
        if not band or not all(p.text for p in band) or sum(p.motion for p in band) < len(band) * 0.55:
            return None
    left = next((p.time + 1 / SCAN_FPS for p in reversed(head) if not p.text), a)
    right = next((p.time for p in tail if not p.text), min(b, tail[-1].time + 1 / SCAN_FPS))
    if (left - a >= MIN_SECONDS and blocks([p for p in head if p.time < left], SCAN_FPS)) or (
        b - right >= MIN_SECONDS and blocks([p for p in tail if p.time >= right], SCAN_FPS)
    ):
        return None
    return MediaSegment(kind="credits", start_ms=round(left * 1000), end_ms=round(right * 1000), automatic=False)


async def credits(
    path: str,
    duration: float,
    movie: bool,
    device: HardwareDevice | None = None,
    *,
    regions: list[tuple[float, float, list[Preview]]] | None = None,
) -> list[MediaSegment]:
    if regions is None:
        regions = await plan(path, duration, movie)
    result = []
    for a, b, keys in regions:
        if not movie and (roll := await rolling_edges(path, a, b, keys, device)):
            result.append(roll)
            continue
        # Decode once, including the intervals between apparent card changes.
        fps = SCAN_FPS
        samples = await scan(path, a, b, fps, device, movie)
        for left, right in (film_blocks if movie else episode_blocks)(samples, fps):
            right = min(right, b)
            strong = (
                right - left >= 25
                and sum(p.motion for p in samples if left <= p.time < right) >= (right - left) * fps * 0.8
            )
            result.append(
                MediaSegment(kind="credits", start_ms=round(left * 1000), end_ms=round(right * 1000), automatic=strong)
            )
    return result
