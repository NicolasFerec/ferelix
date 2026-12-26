"""Conservative continuity checks for sparse visual observations."""

from itertools import pairwise
from math import ceil
from subprocess import SubprocessError

from .texture import strokes


def steady(rows):
    """Check all audio seconds in a hole, including those with no keyframe."""
    if len(rows) < 3:
        return False
    levels = [r[0] for r in rows]
    if min(levels) < -58 or max(levels) - min(levels) > 19 or any(r[2] > 0.7 for r in rows):
        return False
    return all(sum(abs(x - y) for x, y in zip(a[14:24], b[14:24], strict=True)) < 0.7 for a, b in pairwise(rows))


def card(row):
    return row[1] > 0.82 and row[7] > 0.2 and row[39] > 0.00025 and row[41] > 0.01


def recover(
    times,
    vectors,
    temporal,
    local,
    duration,
    audio,
    origin,
    fetch,
    *,
    adaptive=False,
    gap_fetch=None,
):
    """Return verified links and corrections. Never erase a negative observation in a sparse link."""
    links = set()
    starts = {}
    check = _make_probe(fetch, gap_fetch, adaptive)

    def plain(row):
        return card(row) or (adaptive and row[1] > 0.65 and row[7] > 0.45 and row[41] > 0.25)

    for i in range(1, len(times)):
        a, b = times[i - 1 : i + 1]
        if (
            adaptive
            and 22 < b - a <= 45
            and not plain(vectors[i])
            and min(local[i - 1 : i + 1] + temporal[i - 1 : i + 1]) > 0.88
            and min(row[41] for row in vectors[i - 1 : i + 1]) > 0.08
        ):
            frames = check(a, b, gap=True)
            # A change in the score is common during a long roll. Demand
            # uninterrupted type if the soundtrack alone is inconclusive.
            continuous = steady(audio[int(a - origin) : ceil(b - origin)])
            if frames and sum(text for _, _, text in frames) >= len(frames) * (0.8 if continuous else 1):
                links.add(i)
        if not 22 < b - a <= 45 or not plain(vectors[i]) or min(local[i], temporal[i]) < 0.8:
            continue
        if plain(vectors[i - 1]) and temporal[i - 1] > 0.65 and local[i - 1] > 0.5:
            rows = audio[int(a - origin) : ceil(b - origin)]
            if steady(rows):
                links.add(i)
            else:
                frames = check(a, b, gap=True)
                if (
                    frames
                    and all(dark > (0.65 if adaptive else 0.8) for _, dark, _ in frames)
                    and sum(text for _, _, text in frames) >= len(frames) * 0.7
                ):
                    links.add(i)
        elif (
            i >= 3
            and max(local[i - 2 : i]) < 0.2
            and (
                any(p > 0.95 for p in temporal[: i - 2])
                or (
                    i + 1 < len(times)
                    and card(vectors[i + 1])
                    and local[i + 1] > 0.9
                    and not any(p > 0.7 for p in temporal[:i])
                )
            )
        ):
            # At most one first onset qualifies. Its probe must not consume
            # either of the two probes reserved for gaps later in the roll.
            frames = check(a, b, first=not any(p > 0.7 for p in temporal[:i]))
            last_text = b
            for t, dark, text in reversed(frames):
                if dark < (0.72 if text else 0.95) or last_text - t > 3:
                    break
                if text:
                    last_text = t
                    # Leave a one-second margin after a confirmed scene.
                    starts[b] = min(t + 1, b)
    return links, starts, _transitions(times, vectors, temporal, local, audio, origin)


def _make_probe(fetch, gap_fetch, adaptive):
    budget = 4 if adaptive else 2

    def check(a, b, *, first=False, gap=False):
        nonlocal budget
        if not fetch or (not first and not budget):
            return []
        if not first:
            budget -= 1
        samples = []
        try:
            # Only interior links tolerate different sample timestamps.
            # Onset probes still need the exact first and last text frames.
            read = gap_fetch if gap and gap_fetch else fetch
            for t, frame in read(a, b):
                if not a <= t < b:
                    continue
                gray = frame.convert("L")
                n = gray.width * gray.height
                dark = sum(gray.histogram()[:25]) / n
                ink = strokes(gray)
                samples.append((t, dark, ink[1] > 0.00025 and ink[3] > 0.01))
        except SubprocessError, ValueError:
            return []
        if (
            not samples
            or samples[0][0] - a > 2
            or b - samples[-1][0] > 2
            or any(y[0] - x[0] > 2 for x, y in pairwise(samples))
        ):
            return []
        return samples

    return check


def _transitions(times, vectors, temporal, local, audio, origin):
    transitions = set()
    # Illustrated cards can lose contrast during the fade into a plain roll.
    # Require nearby type, a stable soundtrack and no strongly rejected shot.
    for i in range(1, len(times) - 1):
        if not (
            card(vectors[i]) and temporal[i] > 0.8 and local[i] > 0.8 and temporal[i - 1] < 0.35 and local[i - 1] > 0.05
        ):
            continue
        j = i - 1
        while j > 0 and times[i] - times[j] < 26 and temporal[j] > 0.25 and local[j] > 0.05:
            if temporal[j] > 0.9 and local[j] > 0.8:
                break
            j -= 1
        if not (i - j >= 3 and times[i] - times[j] < 26 and temporal[j] > 0.9 and local[j] > 0.8):
            continue
        if not any(r[41] > 0.24 and r[39] > 0.002 for r in vectors[j + 1 : i]):
            continue
        if steady(audio[int(times[j] - origin) : ceil(times[i] - origin)]):
            transitions.update(range(j + 1, i))
    return transitions


def illustrated(parts, times, vectors, temporal, local, audio, origin):
    """Keep repeated clusters of names even when a performance separates them from the roll."""
    if not parts or parts[0][1] - parts[0][0] < 90:
        return parts
    roll = parts[0][0]
    groups = []
    for i, t in enumerate(times):
        if i == 0 or not 8 <= roll - t <= 300:
            continue
        row = vectors[i]
        if not (
            row[8] > 0.5
            and row[7] > 0.1
            and row[39] > 0.0005
            and row[41] > 0.005
            and temporal[i] > 0.6
            and local[i] > 0.4
        ):
            continue
        if not groups or t - groups[-1][-1] > 14:
            groups.append([])
        groups[-1].append(t)

    def continuous(a, b):
        left, right = int(a - origin), ceil(b - origin)
        return 0 <= left < right <= len(audio) and steady(audio[left:right])

    islands = []
    for group in groups:
        a, b = group[0], group[-1]
        if len(group) < 3 or b - a < 12 or not continuous(a, b):
            continue
        islands.append((a, b))
    # One group could be a captioned scene. Require repeated evidence
    # reaching the vicinity of the roll. Never span a long text-free shot.
    if len(islands) < 2 or roll - islands[-1][1] > 60:
        return illustrated_interlude(roll, times, vectors, audio, origin) + parts
    recovered = []
    for a, b in islands:
        if recovered and a - recovered[-1][1] <= 35 and continuous(recovered[-1][1], a):
            recovered[-1] = (recovered[-1][0], b)
        else:
            recovered.append((a, b))
    return recovered + parts


def protect_scene(parts, times, vectors, duration):
    """Stop at a cut from a plain roll to an unlettered shot, even under temporal smoothing."""
    result = []
    resume = 0
    for start, end in parts:
        start = max(start, resume)
        for i in range(2, len(times)):
            if not start < times[i] <= end or duration - times[i] > 90:
                continue
            row = vectors[i]
            if not (
                card(vectors[i - 2])
                and card(vectors[i - 1])
                and row[1] < 0.5
                and row[7] < 0.1
                and row[8] > 0.6
                and row[41] < 0.01
                and row[39] < 0.001
            ):
                continue
            if times[i - 1] - start >= 8:
                result.append((start, times[i - 1]))
            # Black between the scene and a logo is not evidence of credits.
            resume = next(
                (
                    times[j]
                    for j in range(i + 1, len(times))
                    if vectors[j][7] > 0.2 and vectors[j][41] > 0.02 and vectors[j][39] > 0.0005
                ),
                duration,
            )
            start = resume
        if start < end:
            result.append((start, end))
    return result


def trim_prologue(parts, times, vectors):
    """Keep story text before a cut to the first dark credit cards."""
    from bisect import bisect_left

    start, end = parts[0]
    first = bisect_left(times, start)
    # A paragraph or text over live footage can fool both classifiers.
    # Require a visible background change followed by sustained dark cards.
    for i in range(first + 3, len(times) - 2):
        if times[i] > min(start + 35, end - 10):
            break
        if not all(row[1] < 0.8 for row in vectors[first:i]):
            break
        if vectors[i][1] < 0.9:
            continue
        lead = vectors[first:i]
        if not (all(r[7] > 0.15 for r in lead) and any(r[41] > 0.05 for r in lead)):
            break
        for j in range(i, min(i + 4, len(times) - 2)):
            if times[j] - times[i] > 6 or times[j] > end - 10:
                break
            if not all(x[1] > 0.9 for x in vectors[i : j + 3]):
                break
            if card(vectors[j]) and card(vectors[j + 1]):
                return [(times[j], end), *parts[1:]]
        break
    return parts


def illustrated_interlude(roll, times, vectors, audio, origin):
    """Recover a musical title sequence between end cards and a bonus scene."""
    for i in range(2, len(times) - 1):
        a = times[i]
        if not 75 < roll - a <= 300 or not all(card(x) for x in vectors[i - 2 : i]):
            continue
        if vectors[i][7] > 0.1 or vectors[i][8] < 0.65:
            continue
        for j in range(i + 1, len(times) - 1):
            if times[j] - times[j - 1] > 14 or times[j] >= roll - 15:
                break
            if vectors[j + 1][72] > vectors[j][72] - 10:
                continue
            # Stop on the last known musical shot, never on the next scene.
            left, right = int(a - origin), int(times[j] - origin)
            if (
                right - left < 55
                or right + 10 > len(audio)
                or not steady(audio[left:right])
                or sum(x[0] < vectors[j][72] - 8 for x in audio[right : right + 10]) < 6
            ):
                break
            names = [k for k in range(i + 1, j) if vectors[k][39] > 0.002 and vectors[k][41] > 0.025]
            if (
                len(names) >= 4
                and times[names[0]] - a <= 12
                and times[j] - times[names[-1]] <= 14
                and all(times[y] - times[x] <= 55 for x, y in pairwise(names))
                and all(v[8] > 0.5 for v in vectors[i:j])
            ):
                return [(times[names[0]], times[j])]
            break
    return []
