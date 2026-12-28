import json
import re
import subprocess
from math import ceil

from app.services import background_process


def chapters(path, executable):
    try:
        return _read_chapters(path, executable)
    except OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError:
        # Without reliable cues scan the full tail.
        return []


def _read_chapters(path, executable):
    result = background_process.run(
        [
            executable,
            "-v",
            "error",
            "-show_chapters",
            "-of",
            "json",
            str(path.resolve()),
        ],
        capture_output=True,
        check=True,
        timeout=25,
    )
    data = json.loads(result.stdout)
    return [(float(ch["start_time"]), ch.get("tags", {}).get("title", "")) for ch in data.get("chapters", [])]


def named(name):
    return re.fullmatch(r"(end\s+|closing\s+)?credits?|générique( de fin)?", name.strip(), re.IGNORECASE)


def seek_start(chapters, duration, film):
    start = max(0, duration - (780 if film else 290))
    # A film may have illustrated credits before its last named roll.
    # Only narrow the scan on an episode with one unambiguous ending cue.
    cues = [t for t, name in chapters if named(name)]
    if not film and len(cues) == 1 and start < cues[0] < duration - 20:
        return max(start, cues[0] - 40)
    return start


def nearby(parts, chapters, times, vectors=None):
    """Snap a supported start to a nearby cue. Never extend over another segment."""
    out = []
    for start, end in parts:
        pos = times.index(start)
        prior = times[pos - 1] if pos else start
        candidates = []
        for t, name in chapters:
            explicit = named(name)
            if t < prior or t < start - 24 or t > end - 8 or t > start + (20 if explicit else 2):
                continue
            if out and t <= out[-1][1]:
                continue
            if start - t > 6 or t == prior:
                # A chapter in a long gap is useful for a cut to black.
                # It must not move the skip over a visible preceding shot.
                if not pos or vectors is None or vectors[pos][1] < 0.85:
                    continue
                if prior == t and vectors[pos - 1][1] < 0.98:
                    continue
                if (
                    not explicit
                    and start - t > 12
                    and abs(prior - t) > 0.25
                    and not (
                        start - t <= 16
                        and len(vectors[pos]) >= 42
                        and vectors[pos][7] > 0.85
                        and vectors[pos][41] > 0.2
                    )
                ):
                    continue
            candidates.append((not explicit, abs(t - start), t))
        if candidates:
            start = min(candidates)[2]
        out.append((start, end))
    return out


def film_start(hints, duration, full):
    """Keep 150 s of lead-in and at least eight minutes for earlier cards."""
    cues = [t for t, _ in hints if full < t < duration - 45]
    if not cues:
        return full
    return max(full, duration - max(480, ceil(duration - max(cues)) + 150))
