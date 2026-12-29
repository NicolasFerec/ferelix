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
        for t, _ in chapters:
            # Even a named cue may be wrong. Only refine the visually detected
            # boundary, without jumping back across the preceding sampled shot.
            if t < prior or abs(t - start) > 2 or t > end - 8:
                continue
            if out and t <= out[-1][1]:
                continue
            if t == prior and (not pos or vectors is None or vectors[pos - 1][1] < 0.98):
                continue
            candidates.append((abs(t - start), t))
        if candidates:
            start = min(candidates)[1]
        out.append((start, end))
    return out


def film_start(hints, duration, full):
    """Keep 150 s of lead-in and at least eight minutes for earlier cards."""
    cues = [t for t, _ in hints if full < t < duration - 45]
    if not cues:
        return full
    return max(full, duration - max(480, ceil(duration - max(cues)) + 150))
