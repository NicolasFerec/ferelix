"""Bounded second pass on films with evidence of a missing illustrated sequence."""

from bisect import bisect_left
from statistics import pstdev
from subprocess import SubprocessError

from .acoustic import aligned
from .continuity import steady
from .windows import runs


def candidates(times, temporal, local, audio, origin, roll):
    # Intersect low-variation soundtrack runs with weak visual evidence.
    groups = []
    for i in range(max(0, int(roll - origin) - 320), int(roll - origin) - 7, 4):
        rows = audio[i : i + 8]
        if len(rows) < 8 or not steady(rows):
            continue
        levels = [r[0] for r in rows]
        if min(levels) < -49 or max(levels) - min(levels) > 10:
            continue
        if groups and i - groups[-1][1] <= 4:
            groups[-1][1] = i + 8
        else:
            groups.append([i, i + 8])
    windows = []
    for left, right in groups:
        a, b = origin + left, origin + right
        if b - a < 40:
            continue
        region = range(bisect_left(times, a), bisect_left(times, b))
        if not region:
            continue
        strong = any(temporal[j] > 0.6 and local[j] > 0.3 for j in region)
        stable = pstdev(r[0] for r in audio[left:right]) < 2.8
        if strong or (stable and any(temporal[j] > 0.1 and local[j] > 0.2 for j in region)):
            windows.append((a, min(b + 6, roll)))
    return windows


def confirmed(times, vectors, temporal, local):
    """Use a consensus of nearby predictions. Never bridge a missing or rejected shot."""
    good = [p > 0.55 and q > 0.32 for p, q in zip(temporal, local, strict=True)]
    active = [
        ok or (0 < i < len(times) - 1 and temporal[i] > 0.28 and good[i - 1] and good[i + 1])
        for i, ok in enumerate(good)
    ]
    result = []
    for a, b in runs(times, active, max_gap=3):
        if times[b] - times[a] < 12:
            continue
        if sum(temporal[a : b + 1]) / (b - a + 1) < 0.72:
            continue
        if sum(v[41] > 0.01 and v[39] > 0.00025 for v in vectors[a : b + 1]) < 3:
            continue
        result.append((times[a], times[b]))
    return result


def refine_film(parts, times, vectors, audio, origin, worker, fetch, vector, *, predictions=None):
    temporal, local = predictions if predictions is not None else worker.scores(times, vectors)
    # A blank or a dim scene at resumption can inherit the next card's score.
    # Require positive local evidence before resuming on a coloured roll.
    safe = []
    for a, b in parts:
        i = bisect_left(times, a)
        if (
            safe
            and a - safe[-1][1] > 12
            and i + 1 < len(times)
            and times[i] == a
            and local[i] < 0.25
            and vectors[i][7] < 0.2
            and vectors[i][41] < 0.01
            and local[i + 1] > 0.8
            and vectors[i + 1][41] > 0.1
        ):
            a = times[i + 1]
        if b > a:
            safe.append((a, b))
    # Anchor probes to the original roll. Trimming a later resumption must
    # not shift the sampling grid or allow probes into a protected scene.
    roll = next((a for a, b in parts if b - a >= 85), None)
    if roll is None:
        return safe
    budget = 210
    extra = []
    for a, b in candidates(times, temporal, local, audio, origin, roll):
        if budget < 20:
            break
        b = min(b, a + budget)
        if any(x <= a and y >= b for x, y in safe):
            continue
        budget -= b - a
        frames = []
        ts = []
        prev = None
        try:
            for t, im in fetch(a, b):
                if not a <= t < b or (ts and t - ts[-1] < 1.4):
                    continue
                fields, prev = vector(im, prev, worker.model)
                frames.append(fields)
                ts.append(t)
            if len(ts) < 6:
                continue
            sound = aligned(ts, origin, audio)
        except ValueError, SubprocessError:
            continue
        values = [x + y for x, y in zip(frames, sound, strict=True)]
        p, q = worker.specialist().scores(ts, values)
        extra.extend(confirmed(ts, values, p, q))
    result = []
    for a, b in sorted(safe + extra):
        if result and result[-1][1] >= a:
            result[-1] = (result[-1][0], max(result[-1][1], b))
        else:
            result.append((a, b))
    return result
