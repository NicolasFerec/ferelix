"""Exercise the real NVIDIA filter against software-decoded, native-size H.264 frames."""

import itertools
import math
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path


def reference(frame: bytes, previous: bytes, width: int, height: int) -> list[int]:
    size = width * height
    y, u, v = frame[:size], frame[size : size * 5 // 4], frame[size * 5 // 4 :]
    hist = Counter(y)
    black = sum(count for level, count in hist.items() if level < 28)
    levels = sorted(hist)

    def percentile(rank: int) -> int:
        return next(x for x in levels if sum(hist[j] for j in levels if j <= x) >= rank)

    saturation = sum(math.isqrt((a - 128) ** 2 + (b - 128) ** 2) for a, b in zip(u, v, strict=True))
    difference = sum(abs(a - b) for a, b in zip(y, previous[:size], strict=False))
    active = []
    for pos in range(0, size, width):
        line = y[pos : pos + width]
        if sum(abs(a - b) >= 36 for a, b in itertools.pairwise(line)) >= 12:
            active.append(pos // width)
    bands = []
    for i, row in enumerate(active):
        if not i or row - active[i - 1] > 2:
            bands.append(0)
        bands[-1] += 1
    low = percentile(size // 10)
    rows = sum(2 <= n <= 25 for n in bands) if width == 960 and (black * 100 // size >= 60 or low >= 38) else 0
    return [size, black, min(y), low, percentile(size * 9 // 10), max(y), saturation, difference, rows]


def verify(tool: str, movie: Path, width: int) -> None:
    height = 128
    size = width * height
    # Solid fields, sharp type-like bands and non-neutral chroma.
    stripes = bytes(200 if (x // 12) % 2 and y % 16 < 5 else 16 for y in range(height) for x in range(width))
    chroma = bytes([101]) * (size // 4) + bytes([160]) * (size // 4)
    video = b"".join(y + chroma for y in (bytes([16]) * size, stripes, bytes([210]) * size))
    encode = f"ffmpeg -v error -f rawvideo -pix_fmt yuv420p -s {width}x{height} -i - -c:v libx264 -g 1 -qp 8 -y"
    subprocess.run([*encode.split(), str(movie)], input=video, check=True)
    raw = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(movie), "-f", "rawvideo", "-"])
    args = [tool, "-v", "error", "-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-i", str(movie)]
    scale = f"scale_cuda={width}:-2:format=yuv420p:interp_algo=bilinear,ferelix_cuda="
    for mode in ("threshold=28", "pixel=0.0547"):
        output = subprocess.check_output([*args, "-vf", scale + mode, "-f", "null", "-"])
        previous = b""
        for index, line in zip(range(3), output.splitlines(), strict=True):
            step = size * 3 // 2
            frame = raw[index * step : (index + 1) * step]
            expected = reference(frame, previous, width, height)
            if mode.startswith("pixel"):
                expected[2:] = [0] * 7
            actual = list(map(int, line.split()[1:]))
            if expected != actual:
                raise ValueError(f"{width} {mode} frame {index}: {actual} != {expected}")
            previous = frame


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        for w in (480, 960):
            verify(sys.argv[1], Path(tmp) / "sample.mkv", w)
    print("CUDA statistics verified")
