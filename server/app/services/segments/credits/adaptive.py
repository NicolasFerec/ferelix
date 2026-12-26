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
    _bridge_fades(times, vectors, temporal, local, active)
    result = []
    for a, b in runs(times, active, max_gap=3):
        if times[b] - times[a] < 12:
            continue
        if sum(temporal[a : b + 1]) / (b - a + 1) < 0.72:
            continue
        if sum(v[41] > 0.01 and v[39] > 0.00025 for v in vectors[a : b + 1]) < 3:
            continue
        result.append((times[a], times[b]))
    result.extend(_graphic_runs(times, vectors, temporal, local))
    return _join_lettered(_union(result), times, vectors, temporal, local)


def _union(parts):
    result = []
    for a, b in sorted(parts):
        if result and result[-1][1] >= a:
            result[-1] = (result[-1][0], max(result[-1][1], b))
        else:
            result.append((a, b))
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
    return _union(safe + extra)


def _bridge_fades(times, vectors, temporal, local, active):
    """Heal short dips between two confident cards only on continuous sound."""
    previous = None
    for i, yes in enumerate(tuple(active)):
        if not yes:
            continue
        if previous is not None and i > previous + 1 and times[i] - times[previous] <= 8:
            gap = range(previous + 1, i + 1)
            rows = vectors[previous : i + 1]
            if (
                all(times[j] - times[j - 1] <= 3 for j in gap)
                and min(temporal[previous : i + 1]) > 0.20
                and min(local[previous : i + 1]) > 0.08
                and all(len(row) == 104 for row in rows)
                and steady([row[72:] for row in rows])
                and max(row[72] for row in rows) - min(row[72] for row in rows) < 8
            ):
                active[previous + 1 : i] = [True] * (i - previous - 1)
        previous = i


def _graphic_runs(times, vectors, temporal, local):
    """Check repeated dark or light lettering on an illustrated background."""
    marked = [_lettered(row) for row in vectors]
    # A local classifier can miss lettering during a pan across a drawing.
    # Require dense samples, sustained music and repeated confident cards.
    plausible = [
        (p > 0.24 and q > 0.16) or (text and p > 0.12 and q > 0.08)
        for text, p, q in zip(marked, temporal, local, strict=True)
    ]
    for a, b in runs(times, plausible, max_gap=3):
        while a < b and min(temporal[a], local[a]) < 0.25:
            a += 1
        while a < b and min(temporal[b], local[b]) < 0.25:
            b -= 1
        if times[b] - times[a] < 22:
            continue
        region = slice(a, b + 1)
        if sum(marked[region]) < 0.4 * (b - a + 1):
            continue
        if sum(p > 0.55 and q > 0.4 for p, q in zip(temporal[region], local[region])) < 5:
            continue
        if sum(temporal[region]) + sum(local[region]) < 1.17 * (b - a + 1):
            continue
        if not steady([row[72:] for row in vectors[region]]):
            continue
        yield times[a], times[b]


def _join_lettered(parts, times, vectors, temporal, local):
    joined = []
    for a, b in parts:
        if joined and a - joined[-1][1] <= 16:
            i = bisect_left(times, joined[-1][1])
            j = bisect_left(times, a)
            rows = vectors[i : j + 1]
            if (
                all(times[k] - times[k - 1] <= 3 for k in range(i + 1, j + 1))
                and all(_lettered(row) for row in rows)
                and min(temporal[i : j + 1]) > 0.10
                and min(local[i : j + 1]) > 0.05
                and steady([row[72:] for row in rows])
            ):
                joined[-1] = (joined[-1][0], b)
                continue
        joined.append((a, b))
    return joined


def _lettered(row):
    return max(row[39], row[48]) > 0.00025 and row[60] > 0.05 and row[62] > 0.024
