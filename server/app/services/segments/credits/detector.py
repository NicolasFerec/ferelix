"""Experimental end credits detector. The baseline visual model uses Pillow and Python."""

from itertools import pairwise
from math import exp, tanh

from PIL import Image, ImageChops, ImageStat


def describe(frame, previous):
    """Use only the thumbnail, never the timestamp, path or marker."""
    gray = frame.convert("L")
    width, height = gray.size
    if gray.size not in {(96, 54), (192, 108), (384, 216)}:
        raise ValueError("Unsupported thumbnail size")
    hist = gray.histogram()
    n = width * height
    fields = [sum(hist[:v]) / n for v in (10, 25, 50, 100, 160, 210, 240)]
    fields += [max(hist) / n, gray.entropy() / 8, ImageStat.Stat(gray).stddev[0] / 100]
    r, g, b = frame.convert("RGB").split()
    for a, other in [(r, g), (g, b)]:
        fields.append(ImageStat.Stat(ImageChops.difference(a, other)).mean[0] / 50)
    for dx, dy in [(1, 0), (0, 1)]:
        edges = ImageChops.difference(
            gray.crop((dx, dy, width, height)),
            gray.crop((0, 0, width - dx, height - dy)),
        )
        h = edges.histogram()
        fields += [sum(h[v:]) / n for v in (12, 40, 90)]
        # Spatial distribution of high contrast strokes and quiet borders.
        cells = list(edges.resize((6, 3), resample=Image.Resampling.BOX).tobytes())
        fields += [sum(cells[j::6] + cells[5 - j :: 6]) / 300 for j in range(3)]
        fields += [sum(cells[j : j + 6]) / 300 for j in (0, 6, 12)]
    if previous is None:
        fields += [0.0, 0.0]
    else:
        delta = ImageChops.difference(gray, previous)
        fields += [ImageStat.Stat(delta).mean[0] / 100, sum(delta.histogram()[32:]) / n]
    # Text strokes concentrate in narrow horizontal bands with quiet
    # gaps between lines. Keep this profile separate from average edges.
    edges = ImageChops.difference(gray.crop((1, 0, width, height)), gray.crop((0, 0, width - 1, height)))
    mask = edges.point([255 if v >= 36 else 0 for v in range(256)])
    profile = mask.resize((1, height), resample=Image.Resampling.BOX).tobytes()
    for threshold in (6, 20):
        active = [v >= threshold for v in profile]
        fields += [
            sum(active) / height,
            sum(a != b for a, b in pairwise(active)) / height,
        ]
    fields += [
        max(profile) / 255,
        sum(abs(a - b) for a, b in pairwise(profile)) / (255 * height),
    ]
    return fields, gray


def features(times, vectors):
    if len(times) != len(vectors) or any(t >= u for t, u in pairwise(times)):
        raise ValueError("Expected distinct ascending timestamps")
    for i, (t, row) in enumerate(zip(times, vectors)):
        context = [row]
        for direction in (-1, 1):
            j = i + direction
            while 0 <= j < len(times) and abs(times[j] - t) <= 12:
                context.append(vectors[j])
                j += direction
        yield [*row, *(sum(col) / len(context) for col in zip(*context))]


def probability(row, model):
    x = [max(-5, min(5, (v - m) / s)) for v, m, s in zip(row, model["mean"], model["scale"], strict=True)]
    hidden = [
        tanh(b + sum(v * w for v, w in zip(x, weights, strict=True)))
        for b, weights in zip(model["bias"], model["weights"], strict=True)
    ]
    logit = model["offset"] + sum(v * w for v, w in zip(hidden, model["output"], strict=True))
    return 1 / (1 + exp(-max(-60, min(60, logit))))
