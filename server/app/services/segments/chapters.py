"""Chapter hints and conservative checks near the last shot."""

import math
import re

from .extract import ffmpeg


def chapter_cut(metadata: str) -> int:
    """Only delay a chapter when two dark keyframes confirm a cut near it."""
    frames = [
        (float(t), float(high))
        for t, high in re.findall(r"pts_time:\s*([-+0-9.eE]+)\s+lavfi\.signalstats\.YHIGH=(\d+)", metadata)
    ]
    for (before, light), (cut, dark), (after, confirmation) in zip(frames, frames[1:], frames[2:], strict=False):
        if (
            -1.5 <= before < cut
            and cut - before <= 2
            and 0 < cut <= 1.5
            and 0.15 <= after - cut <= 2
            and light >= 32
            and max(dark, confirmation) <= 12
        ):
            return math.ceil(cut * 1000)
    return 0


async def delay(path: str, start_ms: int) -> int:
    try:
        log = await ffmpeg([
            "-skip_frame",
            "nokey",
            "-noaccurate_seek",
            "-ss",
            str(start_ms / 1000),
            "-t",
            "12",
            "-i",
            path,
            "-map",
            "0:V:0",
            "-t",
            "3.5",
            "-frames:v",
            "4",
            "-vf",
            "scale=96:54:flags=area,format=gray,signalstats,metadata=print:key=lavfi.signalstats.YHIGH:file=-",
            "-f",
            "null",
            "-",
        ])
        return chapter_cut(log.decode("ascii"))
    except OSError, RuntimeError, TimeoutError, ValueError:
        return 0
