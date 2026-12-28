# SPDX-License-Identifier: GPL-3.0-only
# Python port of Intro Skipper (contributors), modified for Ferelix, 2026-12-24.
"""FFmpeg measurements for the V14 keyframe, interval and cut passes."""

import asyncio
import math
import os
import re
import sys
from contextlib import suppress
from dataclasses import dataclass, replace
from itertools import accumulate, pairwise
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageChops, ImageStat

from app.services import background_process
from app.services.scan_workers import BACKGROUND_PREFIX

from ..extract import _run, probe

CUDA = Path(__file__).resolve().parent.parent.parent.parent.parent / "bin" / "ferelix-cuda"


@dataclass(frozen=True, slots=True)
class Page:
    time: float
    black: int
    floor: int
    low: int
    high: int
    peak: int
    color: float
    change: float
    rows: int
    visual: bool = True
    black_ratio: float | None = None

    @property
    def darkness(self) -> float:
        return self.black / 100 if self.black_ratio is None else self.black_ratio

    @property
    def blank(self) -> bool:
        return self.darkness >= 0.998 and self.peak < 64


def printed(x):
    return float(format(x, ".6g"))


def cuda_pages(data, width):
    if not data.endswith(b"\n"):
        raise ValueError("Incomplete statistics")
    out = []
    for line in data.splitlines():
        time, *fields = line.split()
        t = float(time)
        count, black, floor, low, high, peak, color, change, rows = map(int, fields)
        if not (
            math.isfinite(t)
            and width * 2 <= count <= width * 4096
            and count % (2 * width) == 0
            and 0 <= black <= count
            and 0 <= floor <= low <= high <= peak <= 255
            and 0 <= color <= count // 4 * 181
            and 0 <= change <= count * 255
            and 0 <= rows <= count // width
        ):
            raise ValueError("Invalid statistics")
        out.append(
            Page(
                t,
                black * 100 // count,
                floor,
                low,
                high,
                peak,
                printed(color * 4 / count),
                printed(change / count),
                rows,
                black_ratio=black / count,
            )
        )
    return out


def timeline(pages):
    if all(a.time <= b.time for a, b in pairwise(pages)):
        return pages
    previous = -2
    ordered = []
    for i, f in sorted(enumerate(pages), key=lambda x: x[1].time):
        ordered.append(f if previous + 1 == i else replace(f, change=0))
        previous = i
    return ordered


def lettering(y):
    edges = ImageChops.difference(y, ImageChops.offset(y, 1, 0)).point([int(v >= 36) for v in range(256)])
    rows = lines = quiet = 0
    raw = edges.tobytes()
    for i in range(0, len(raw), y.width):
        if raw.count(1, i + 1, i + y.width) >= 12:
            lines += 1
            quiet = 0
        else:
            quiet += 1
            if quiet == 2:
                rows += 2 <= lines <= 25
                lines = 0
    return rows + (2 <= lines <= 25)


SAT = tuple(bytes(math.isqrt((u - 128) ** 2 + (v - 128) ** 2) for v in range(256)) for u in range(256))


def measure(data, w, h, t, previous):
    size = w * h
    y = Image.frombytes("L", (w, h), data[:size])
    histogram = y.histogram()
    black = sum(histogram[:28]) * 100 // size
    counts = list(accumulate(histogram))
    low, high = (next(i for i, n in enumerate(counts) if n >= rank) for rank in (round(size * 0.1), round(size * 0.9)))
    floor, peak = y.getextrema()
    assert isinstance(floor, int) and isinstance(peak, int)
    mid = (size + len(data)) // 2
    color = sum(SAT[u][v] for u, v in zip(data[size:mid], data[mid:], strict=True)) / (mid - size)
    change = ImageStat.Stat(ImageChops.difference(y, previous)).mean[0] if previous and previous.size == y.size else 0
    rows = lettering(y) if w == 960 and (black >= 60 or low >= 38) else 0
    return Page(
        t, black, floor, low, high, peak, printed(color), printed(change), rows, black_ratio=sum(histogram[:28]) / size
    ), y


SLICE_ERRORS = (
    b"entry_point_offset table is corrupted",
    b"WPP ctb addresses are wrong",
    b"Previous slice segment missing",
)


def hardware(device, stream):
    codec = stream.get("codec_name")
    profile = stream.get("profile") or ""
    fmt = stream.get("pix_fmt")
    if not device or codec not in ("h264", "hevc"):
        return []
    if (codec == "h264" and ("4:2:2" in profile or "4:4:4" in profile)) or (codec == "hevc" and "Rext" in profile):
        return []
    if fmt not in ("yuv420p", "yuvj420p") and not (fmt == "yuv420p10le" and codec == "hevc"):
        return []
    match device.type, sys.platform:
        case "nvidia", _:
            args = ["-hwaccel", "cuda"]
        case "vaapi", "linux":
            args = ["-hwaccel", "vaapi"]
            if device.path:
                args.extend(["-hwaccel_device", device.path])
        case "qsv", "linux":
            args = ["-init_hw_device", "vaapi=va:,vendor_id=0x8086,driver=iHD", "-hwaccel", "vaapi"]
        case "qsv" | "amf", "win32":
            vendor = "0x8086" if device.type == "qsv" else "0x1002"
            args = ["-init_hw_device", f"d3d11va=dx11:,vendor={vendor}", "-hwaccel", "d3d11va"]
        case "videotoolbox", "darwin":
            args = ["-hwaccel", "videotoolbox"]
        case _:
            return []
    return [*args, "-xerror"]


class SliceError(RuntimeError):
    """Retry broken HEVC slice layouts in software with frame threading."""


async def raw_pages(args, label):
    proc = await background_process.spawn(
        *BACKGROUND_PREFIX, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    assert proc.stdout and proc.stderr
    stream = proc.stderr
    headers = asyncio.Queue()
    broken = False

    async def read_headers():
        nonlocal broken
        base = 0.0
        try:
            while line := await stream.readline():
                if "slice" in args and any(error in line for error in SLICE_ERRORS):
                    broken = True
                if label.encode() not in line:
                    continue
                if m := re.search(rb"config in time_base:\s*(\d+)/(\d+)", line):
                    base = int(m[1]) / int(m[2])
                if m := re.search(rb"n:\s*\d+ pts:\s*(-?\d+) pts_time:.*?s:(\d+)x(\d+) ", line):
                    pts, w, h = map(int, m.groups())
                    headers.put_nowait((round(pts * base, 6), w, h))
        finally:
            headers.put_nowait(None)

    task = asyncio.create_task(read_headers())
    result = []
    previous = None
    try:
        async with asyncio.timeout(300):
            while header := await asyncio.wait_for(headers.get(), 10):
                t, w, h = header
                if not 0 < w * h <= 33554432:
                    raise ValueError("Invalid frame dimensions")
                pixels = await proc.stdout.readexactly(w * h + 2 * ((w + 1) // 2) * ((h + 1) // 2))
                page, previous = await asyncio.to_thread(measure, pixels, w, h, t, previous)
                result.append(page)
            await task
            if broken:
                raise SliceError
            if await proc.stdout.read(1) or await proc.wait():
                raise RuntimeError("Bad FFmpeg keyframe stream")
            return result
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
            while await proc.stdout.read(65536):
                pass
            await proc.wait()
        await task


class Reader:
    def __init__(self, path, duration, movie, device):
        self.path = path
        self.duration = duration
        self.movie = movie
        self.offset = max(0.0, duration - (900 if movie else 450))
        self.device = device
        self.hw = []
        self.codec = None
        self.stream = None
        self.ff = [os.getenv("FERELIX_FFMPEG_PATH", "ffmpeg"), "-hide_banner", "-threads", "0", "-loglevel", "info"]

    async def cuda(self, args, width, black=False):
        if not (
            self.codec in ("hevc", "h264")
            and "cuda" in self.hw
            and CUDA.is_file()
            and os.getenv("FERELIX_CUDA_STATS") != "0"
        ):
            return None
        mode = "pixel=0.0548" if black else "threshold=28"
        try:
            logs = []
            data = await _run(
                [
                    str(CUDA),
                    "-hide_banner",
                    "-threads",
                    "0",
                    "-loglevel",
                    "warning",
                    *self.hw,
                    "-hwaccel_output_format",
                    "cuda",
                    *args,
                    "-map",
                    "0:V:0",
                    "-an",
                    "-dn",
                    "-sn",
                    "-fps_mode",
                    "passthrough",
                    "-noautoscale",
                    "-vf",
                    f"scale_cuda={width}:-2:format=yuv420p:interp_algo=bilinear,ferelix_cuda={mode}",
                    "-f",
                    "null",
                    "-",
                ],
                logs,
            )
            if not any(error in line for line in logs for error in SLICE_ERRORS):
                return cuda_pages(data, width)
        except RuntimeError, ValueError, OSError, TimeoutError:
            pass
        return None

    async def keys(self, stop=None):
        if self.stream is None:
            meta = await probe(self.path, "-show_entries", "stream=codec_name,pix_fmt,profile")
            self.stream = next(iter(meta.get("streams", [])), {})
        stream = self.stream
        self.codec = stream.get("codec_name")
        self.hw = hardware(self.device, stream)
        args = [
            "-skip_frame",
            "nokey",
            *(["-thread_type", "slice"] if self.codec == "hevc" else []),
            "-ss",
            str(self.offset),
            "-i",
            self.path,
        ]
        if stop is not None:
            args.extend(["-t", f"{stop - self.offset:.6f}"])
        pages = await self.cuda(args, 960)
        if pages is None:
            pages = await self.raw(args, 960 if self.movie else None, stream.get("pix_fmt"))
        pages = [p if p.time <= self.duration - self.offset else replace(p, visual=False) for p in pages]
        return timeline(pages)

    async def raw(self, args, width, pix_fmt=None):
        label = "showinfo@" + uuid4().hex
        attempts = [self.hw, []] if self.hw else [[]]
        while attempts:
            hw = attempts.pop(0)
            filters = ""
            if width:
                if "cuda" in hw:
                    hw = [*hw, "-hwaccel_output_format", "cuda"]
                    filters = f"scale_cuda={width}:-2:format=yuv420p:interp_algo=bilinear,hwdownload,"
                else:
                    filters = f"scale={width}:-2:flags=bilinear,"
            elif hw and pix_fmt == "yuv420p10le":
                filters = "format=yuv420p10le,"
            if self.codec == "vp9" and "-skip_frame" in args:
                filters = r"select=eq(key\,1)," + filters
            cmd = [
                *self.ff,
                *hw,
                *args,
                "-map",
                "0:V:0",
                "-an",
                "-dn",
                "-sn",
                "-fps_mode",
                "passthrough",
                "-noautoscale",
                "-vf",
                filters + f"format=yuv420p,{label}=checksum=0",
                "-f",
                "rawvideo",
                "-",
            ]
            try:
                return await raw_pages(cmd, label)
            except SliceError:
                i = args.index("-thread_type")
                del args[i : i + 2]
                if not hw:
                    attempts.append([])
            except RuntimeError, OSError, TimeoutError, asyncio.IncompleteReadError:
                if not hw:
                    raise
        raise RuntimeError("No decoder available")

    async def detail(self, start: float, end: float, width: int = 960) -> list[Page]:
        """Resolve only a boundary or an uncertain gap, in absolute time."""
        args = ["-ss", f"{start:.6f}", "-t", f"{end - start:.6f}", "-i", self.path]
        pages = await self.cuda(args, width)
        if not pages or pages[0].time > 0.5 or end - start - pages[-1].time > 0.5:
            pages = await self.raw(args, width)
        return [replace(p, time=start + p.time) for p in timeline(pages) if 0 <= p.time < end - start]

    async def metadata(self, args, filters, width):
        for hw in [self.hw, []] if self.hw else [[]]:
            logs = []
            chain = filters
            if self.movie and "cuda" in hw:
                hw = [*hw, "-hwaccel_output_format", "cuda"]
                chain = f"scale_cuda={width}:-2:format=yuv420p:interp_algo=bilinear,hwdownload,format=yuv420p,{filters}"
            try:
                await _run([*self.ff, *hw, *args, "-an", "-dn", "-sn", "-vf", chain, "-f", "null", "-"], logs)
                return b"".join(logs).decode(errors="replace")
            except RuntimeError, TimeoutError, OSError:
                if not hw:
                    raise
        return ""

    async def intervals(self, a, b, minimum):
        args = ["-ss", str(a), "-skip_frame", "noref", "-i", self.path, "-to", str(b - a)]
        pages = await self.cuda(args, 960, True)
        intervals = []
        if pages:
            start = None
            for f in pages:
                if f.black >= minimum and start is None:
                    start = f.time
                if (f.black < minimum or f is pages[-1]) and start is not None:
                    if f.time - start + 1e-8 >= 0.1:
                        intervals.append((start, f.time))
                    start = None
        else:
            text = await self.metadata(args, f"blackdetect=d=0.1:pix_th=0.0548:pic_th={minimum / 100}", 960)
            intervals = [(float(x), float(y)) for x, y in re.findall(r"black_start:(\S+) black_end:(\S+)", text)]
        return [(max(a, a + x), min(b, a + y)) for x, y in intervals if min(b, a + y) > max(a, a + x)]

    async def cut(self, a, b):
        args = ["-ss", f"{a:.6f}", "-t", f"{b - a:.6f}", "-i", self.path]
        if pages := await self.cuda(args, 480):
            return [replace(f, time=a + f.time) for f in pages]
        try:
            label = "metadata@" + uuid4().hex
            text = await self.metadata(
                args, rf"scale=w=min(480\,iw):h=-2:flags=area,format=yuv420p,signalstats,{label}=print", 480
            )
        except RuntimeError, OSError, TimeoutError:
            return []
        result = []
        text = "\n".join(line for line in text.splitlines() if label in line)
        for chunk in text.split("pts_time:")[1:]:
            fields = dict(re.findall(r"lavfi.signalstats.(\w+)=(\S+)", chunk))
            if "YDIF" in fields:
                result.append(
                    Page(a + float(chunk.split()[0]), 0, 0, 0, int(fields["YHIGH"]), 0, 0, float(fields["YDIF"]), 0)
                )
        return result
