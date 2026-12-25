"""Small bright or dark strokes arranged into lines, without OCR."""

from itertools import pairwise

from PIL import Image, ImageChops


def strokes(gray):
    width, height = gray.size
    # Compare each pixel to both neighbours. A single edge is not a stroke.
    middle = gray.crop((2, 0, width - 2, height))
    left = gray.crop((0, 0, width - 4, height))
    right = gray.crop((4, 0, width, height))
    light = ImageChops.subtract(middle, ImageChops.lighter(left, right))
    dark = ImageChops.subtract(ImageChops.darker(left, right), middle)
    result = []
    for ink in (light, dark):
        hist = ink.histogram()
        result.extend(sum(hist[t:]) / ((width - 4) * height) for t in (28, 60, 110))
        mask = ink.point([255 if v >= 45 else 0 for v in range(256)])
        profile = mask.resize((1, height), Image.Resampling.BOX).tobytes()
        active = [v >= 4 for v in profile]
        result.extend((
            sum(active) / height,
            sum(a != b for a, b in pairwise(active)) / height,
            max(profile) / 255,
        ))
        cells = mask.resize((8, 6), Image.Resampling.BOX).tobytes()
        result.extend((
            max(cells) / 255,
            sum(v > 3 for v in cells) / 48,
            sum(v for j, v in enumerate(cells) if j % 8 in (0, 7)) / 3060,
        ))
    return result


def lettering(gray):
    """Measure grouped short strokes even against a textured backdrop."""
    width, height = gray.size
    center = gray.crop((1, 1, width - 1, height - 1))
    result = []
    for dx, dy in ((1, 0), (0, 1)):
        left = gray.crop((1 - dx, 1 - dy, width - 1 - dx, height - 1 - dy))
        right = gray.crop((1 + dx, 1 + dy, width - 1 + dx, height - 1 + dy))
        bright = ImageChops.subtract(center, ImageChops.lighter(left, right))
        dark = ImageChops.subtract(ImageChops.darker(left, right), center)
        peaks = ImageChops.lighter(bright, dark)
        # A horizontal name has most of its contrasting strokes in
        # a few rows within one region, unlike full-frame texture.
        mask = peaks.point([255 if v >= 36 else 0 for v in range(256)])
        tiles = mask.resize((12, 18), Image.Resampling.BOX).tobytes()
        lines = mask.resize((6, 72), Image.Resampling.BOX).tobytes()
        local = sorted(tiles, reverse=True)
        result.extend((
            local[0] / 255,
            local[3] / 255,
            local[11] / 255,
            sum(v >= 5 for v in tiles) / 216,
            max(lines) / 255,
            sum(v >= 10 for v in lines) / 432,
        ))
        contrasts = [v - max(lines[j - 6], lines[j + 6]) for j, v in enumerate(lines) if 6 <= j < len(lines) - 6]
        result.extend((max(contrasts) / 255, sum(v >= 8 for v in contrasts) / 420))
    return result
