"""Conservative segmentation of per-keyframe predictions."""


def runs(times, active, *, max_gap=12):
    start = None
    for i, yes in enumerate(active):
        if start is not None and (not yes or times[i] - times[i - 1] > max_gap):
            yield start, i - 1
            start = None
        if start is None and yes:
            start = i
    if start is not None:
        yield start, len(times) - 1


def guard(parts, times, vectors, duration, film):
    """Keep clusters with sustained evidence near the end. Never skip a long gap."""
    selected = []
    boundary = duration
    for j in reversed(range(len(parts))):
        start, end = parts[j]
        if boundary - end > (90 if film else 75):
            break
        idx = times.index(start)
        # A fade to black just before the first strong prediction is
        # common with long GOPs. Only extend to an observed black frame.
        if (
            idx
            and times[idx - 1] > (parts[j - 1][1] if j else 0)
            and start - times[idx - 1] <= 12
            and vectors[idx - 1][1] > 0.997
        ):
            start = times[idx - 1]
        selected.append((start, end))
        boundary = start
    return selected[::-1]
