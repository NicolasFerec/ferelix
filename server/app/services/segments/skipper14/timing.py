# SPDX-License-Identifier: GPL-3.0-only
# Python port of Intro Skipper (contributors), modified for Ferelix, 2026-12-24.
"""Embedded chapters and TimeAdjustmentHelper with V14 runner defaults."""

import re
from uuid import uuid4

from ..extract import ffmpeg, probe
from .rolls import Part
from .video import Reader, hardware

INTRO = re.compile(
    r"(^[\s0-9.\u266A-]*|/\s*)((Intro|Introduction)(\s+Start)?:?$|(OP[0-9]*|Opening|Abertura|\u30AA\u30FC\u30D7\u30CB\u30F3\u30B0|(Main\s+)?Titles?)(\s+(Theme|Song|Music|Credits|Titles?|Sequences?|Start))?(?![\s:]+End)\s*($|[-\u2013\u2014/:(]))",
    re.IGNORECASE,
)
CREDITS = re.compile(
    r"(^[0-9.\s\u266A]*|[+,;:]\s*)((The\s+)?Credits?|(Mixed\s+)?(ED[0-9]*(v[0-9]+)?|Ending)|Outro|Closing|Cast\s+List|Abspann|Encerramento|\u30A8\u30F3\u30C7\u30A3\u30F3\u30B0)(\s+(Theme|Song|Music|Start))?(?![\s:]+End)\s*($|:|[-\u2013\u2014]\s)|(^|[^a-z])(End|Ending|Closing|Early|Final)\s+(Credits?|Titles?)(?![a-z])(?![\s:]+End)",
    re.IGNORECASE,
)
PREVIEW = re.compile(
    r"(^|\s)(Preview|PV|Sneak\s?Peek|Coming\s?(Up|Soon)|Next\s+(time|on|episode)|Extra|Teaser|Trailer)(?![\s:]+End)(\s|:|$)",
    re.IGNORECASE,
)


def matches(name, mode):
    if name.casefold().startswith("[sponsorblock]:"):
        label = name.split(":", 1)[1].strip().casefold()
        if label in {"intro": ["intro"], "credits": ["outro", "endcards/credits"], "preview": ["preview"]}[mode]:
            return True
    return bool({"intro": INTRO, "credits": CREDITS, "preview": PREVIEW}[mode].search(name))


async def embedded(file):
    data = await probe(file.file_path, "-show_chapters", "-show_entries", "stream=codec_name,pix_fmt,profile")
    if "chapters" not in data:
        raise ValueError("Chapters unreadable")
    result = []
    for item in data["chapters"]:
        start = round(float(item["start_time"]) * 1000) / 1000
        if 0 <= start < file.duration:
            result.append((start, item.get("tags", {}).get("title", "")))
    return sorted(result, key=lambda p: p[0]), next(iter(data.get("streams", [])), {})


def chapter(chapters, duration, mode, after=None):
    reverse = mode != "intro" and after is None
    for i in reversed(range(len(chapters))) if reverse else range(len(chapters)):
        t, name = chapters[i]
        end = chapters[i + 1][0] if i + 1 < len(chapters) else duration
        if not 15 <= end - t <= (450 if mode == "credits" else 120) or not matches(name, mode):
            continue
        if after is not None:
            if t < after:
                continue
        else:
            adjacent = i - 1 if reverse else i + 1
            if 0 <= adjacent < len(chapters) and matches(chapters[adjacent][1], mode):
                continue
        return Part(t, end, "chapter")
    return None


async def snap(file, a, b, end, codec):
    args = ["-ss", str(a), "-i", file.file_path, "-to", str(b - a)]
    logs = []
    try:
        await ffmpeg(
            ["-vn", "-sn", "-dn", *args, "-af", "silencedetect=noise=-50dB:duration=0.1", "-f", "null", "-"],
            diagnostics=logs,
        )
        for start, stop in re.findall(rb"silence_start: (\S+).*?silence_end: (\S+)", b"".join(logs), re.DOTALL):
            x, y = a + float(start), a + float(stop)
            if a <= x <= b and y - x >= 0.33:
                end = x
                break
    except RuntimeError, TimeoutError, OSError, ValueError:
        pass
    if not codec:
        return end
    logs = []
    label = "showinfo@" + uuid4().hex
    filters = ("select=key," if codec == "vp9" else "") + label
    await ffmpeg(
        [
            "-skip_frame",
            "nokey",
            *(["-thread_type", "slice"] if codec == "hevc" else []),
            *args,
            "-an",
            "-dn",
            "-sn",
            "-vf",
            filters,
            "-f",
            "null",
            "-",
        ],
        diagnostics=logs,
    )
    keys = [a + float(x) for x in re.findall(label.encode() + rb".*?pts_time:\s*(\S+)", b"".join(logs))]
    return min((x for x in keys if a <= x <= b), key=lambda x: abs(x - end), default=end)


async def blackout(file, end, stream, device):
    # Chromaprint stops matching before the audio transition. Only move
    # forward into a sustained blackout contiguous with the predicted cut.
    reader = Reader(file.file_path, file.duration, False, device)
    reader.codec = stream.get("codec_name")
    reader.hw = hardware(device, stream)
    try:
        frames = await reader.detail(max(0, end - 0.5), min(file.duration, end + 4), 320)
    except RuntimeError, TimeoutError, OSError, ValueError:
        return None
    since = previous = None
    for frame in frames:
        if not frame.blank:
            since = None
        elif since is None or previous is None or frame.time - previous > 0.15:
            since = frame.time
        elif frame.time - since >= 0.3:
            return frame.time
        previous = frame.time
    return None


async def adjust(file, chapters, p, codec, opening=None):
    if p.source in {"protected", "short"}:
        return p

    def nearest(t, left, right):
        return min(
            (x for x, _ in chapters if t - left - 0.001 <= x <= t + right + 0.001), key=lambda x: abs(x - t), default=t
        )

    start, end = p.start, p.end
    named = p.source == "chapter"
    if start <= 2.001:
        start = 0
    elif not named:
        start = nearest(start, 2, 5)
    if end >= file.duration - 2.001:
        end = file.duration
    elif not named:
        if opening and p.source == "audio" and end - start >= 30:
            cut = await blackout(file, end, *opening)
            if cut is not None:
                return Part(start, cut, p.source)
        end = nearest(end, 5, 2)
        end = await snap(file, max(0, end - 5), min(file.duration, end + 2), end, codec)
    return Part(start, end, p.source)
