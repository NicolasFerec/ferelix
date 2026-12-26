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
    """A later logo must not invalidate an independently supported roll."""
    selected = []
    limit = 90 if film else 75
    boundary = duration
    connected = True
    for j in reversed(range(len(parts))):
        start, end = parts[j]
        connected = connected and boundary - end <= limit
        boundary = start
        # A short fragment may be supported by a nearby chain reaching EOF.
        # Longer earlier rolls stand on their own, without skipping any gap.
        if end - start < 100 and not connected:
            continue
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
    return selected[::-1]
