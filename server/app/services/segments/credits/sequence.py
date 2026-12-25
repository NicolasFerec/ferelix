from .windows import guard, runs


def segment(
    times,
    vectors,
    temporal,
    local,
    duration,
    film,
    *,
    high=0.70,
    low=0.50,
    veto=0.12,
    gap=22,
    tail=12,
    links=(),
    transitions=(),
):
    """Grow from confident frames. Large GOP gaps require matching strong edges."""
    active, anchors = _frame_flags(times, vectors, temporal, local, duration, film, transitions, high, low, veto)
    spans = _join_spans(times, active, anchors, links, gap)
    out = []
    after_bonus = False
    for a, b in spans:
        # Without a preceding observation there is no evidence for the
        # transition. Do not equate the seek position with the first credit.
        if a == 0:
            continue
        if (
            b - a < 2
            or times[b] - times[a] < 10
            or sum(anchors[a : b + 1]) < 2
            or sum(temporal[a : b + 1]) / (b - a + 1) < 0.61
        ):
            continue
        a, b = _trim(a, b, times, vectors, temporal, local, duration, tail, links, bool(out))
        if times[b] - times[a] < 8:
            continue
        # A long run of credits superimposed on full-frame moving footage
        # can contain bonus scenes. Retain the subsequent plain roll only.
        if film and times[b] - times[a] >= 120 and duration - times[b] > tail:
            busy = sum(row[7] < 0.16 and row[8] > 0.65 for row in vectors[a : b + 1])
            if busy > 0.8 * (b - a + 1) and sum(row[1] > 0.85 and row[7] > 0.4 for row in vectors[b + 1 :]) >= 3:
                after_bonus = True
                continue
        if after_bonus:
            while a < b and vectors[a][1] < 0.8:
                a += 1
            if times[b] - times[a] < 8:
                continue
            after_bonus = False
        end = times[b]
        if duration - end <= tail and min(temporal[b:]) > 0.48 and min(local[b:]) > 0.05 and all(active[b:]):
            end = duration
        out.append((times[a], end))
    if out and duration - out[-1][1] > (90 if film else 75):
        return [v for v in out if v[1] - v[0] >= 100 and v[0] > times[0]]
    return [(a, b) for a, b in guard(out, times, vectors, duration, film) if a > times[0]]


def _frame_flags(times, vectors, temporal, local, duration, film, transitions, high, low, veto):
    active = [
        (a >= low and b >= veto) or (a > 0.91 and b > 0.02) or (a > 0.22 and b > 0.93)
        for a, b in zip(temporal, local, strict=True)
    ]
    for i in transitions:
        active[i] = True
    anchors = [a >= high and b >= 0.25 for a, b in zip(temporal, local, strict=True)]
    # A short scene between the roll and a final logo is easily smoothed
    # away by the temporal network. Treat the first local drop as a stop.
    for i in range(2, len(times)):
        if (
            duration - times[i] <= 45
            and local[i] < 0.12
            and all(local[j] > 0.85 and vectors[j][1] > 0.8 for j in (i - 1, i - 2))
            and vectors[i][1] < 0.8
        ):
            active[i] = False
    # Silent, flat distributor cards can follow a roll of high confidence.
    # Require evidence all the way to EOF. A textured shot vetoes extension.
    if film and len(times) > 3 and len(vectors[-1]) == 104 and duration - times[-1] < 5:
        for i in range(len(times) - 2, 0, -1):
            if duration - times[i] > 38:
                break
            if temporal[i] > 0.9 and local[i] > 0.9 and vectors[i][1] > 0.85:
                if all(v[7] > 0.4 and v[72] < -55 and v[74] > 0.5 for v in vectors[i + 1 :]) and all(
                    y - x <= 10 for x, y in zip(times[i:-1], times[i + 1 :], strict=True)
                ):
                    active[i + 1 :] = [True] * (len(times) - i - 1)
                break
    return active, anchors


def _join_spans(times, active, anchors, links, gap):
    # Only join a sparse roll if both observations on either side are strong.
    spans = []
    for a, b in runs(times, active, max_gap=12):
        if (
            spans
            and spans[-1][1] == a - 1
            and (a in links or (times[a] - times[a - 1] <= gap and all(anchors[a - 1 : a + 1])))
        ):
            spans[-1] = (spans[-1][0], b)
        else:
            spans.append((a, b))
    return spans


def _trim(a, b, times, vectors, temporal, local, duration, tail, links, resuming):
    while (
        a < b
        and temporal[a] < 0.53
        and local[a] < 0.72
        and not (
            a + 1 < len(temporal)
            and temporal[a] >= 0.5
            and temporal[a + 1] > 0.8
            and local[a] > 0.4
            and local[a + 1] > 0.3
        )
    ):
        a += 1
    # On resumption do not absorb the preceding shot into a plain roll.
    if resuming and len(vectors[a]) >= 42:
        for j in range(a + 1, b):
            if times[j] - times[a] > 7 or local[j - 1] > 0.5:
                break
            if vectors[j][1] > 0.9 and vectors[j][41] > 0.02 and local[j] > 0.85:
                a = j
                break
    while b > a and temporal[b] < 0.49 and local[b] < 0.72:
        b -= 1
    if duration - times[b] > tail and b + 1 not in links:
        while b > a and (temporal[b] < 0.83 or local[b] < 0.25):
            b -= 1
    return a, b
