"""Find missing openings without changing primary markers or training on external labels."""

import os
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from app.services import background_process

from ..skipper14.fingerprint import STEP
from .variants import recover


def fingerprint(item):
    # Decode once, straight into Chromaprint. A reference only needs its marked clip.
    start, end = item["marker"] or (0, min(item["limit"], item["duration"] / 3))
    try:
        raw = background_process.check_output(
            [
                os.getenv("FERELIX_FFMPEG_PATH", "ffmpeg"),
                "-nostdin",
                "-v",
                "error",
                "-threads",
                "2",
                "-ss",
                str(start),
                "-i",
                item["path"],
                "-map",
                "0:a:0",
                "-t",
                str(end - start),
                "-ac",
                "2",
                "-f",
                "chromaprint",
                "-fp_format",
                "raw",
                "-",
            ],
            timeout=150,
            stderr=subprocess.DEVNULL,
        )
        return np.frombuffer(raw, "<u4")
    except OSError, ValueError, subprocess.SubprocessError:
        return np.empty(0, dtype="<u4")


def match(left, right, reference=False):
    """Vote on offsets using unique words, then check every aligned word for continuity."""
    if min(len(left), len(right)) < 80:
        return None
    values, a, b = np.intersect1d(left, right, return_indices=True)
    if len(values) < 8:
        return None
    hits = []
    for shift, votes in Counter((b - a).tolist()).most_common(4):
        if votes < 8:
            break
        i, j = max(0, -shift), max(0, shift)
        n = min(len(left) - i, len(right) - j)
        errors = np.bitwise_count(left[i : i + n] ^ right[j : j + n])
        good = np.flatnonzero(errors <= 6)
        for run in np.split(good, np.flatnonzero(np.diff(good) > 10) + 1):
            if len(run) < 75:
                continue
            # Stationary background noise often passes the loose bit threshold.
            # Anchor both edges on near-identical, changing acoustic words.
            anchors = run[errors[run] <= 2]
            if len(anchors) < 8 or max(anchors[0] - run[0], run[-1] - anchors[-1]) * STEP > 2:
                continue
            lo, hi = int(run[0]), int(run[-1]) + 1
            width = hi - lo
            # Chromaprint needs roughly 2.6 seconds of context. Stay inside the match.
            duration = width * STEP + 2
            if not (12 if reference else 20) <= duration <= 240:
                continue
            if reference and width < 0.88 * len(right):
                continue
            if len(run) < 0.8 * width or len(np.unique(left[i + lo : i + hi])) < 0.7 * width:
                continue
            if any(part.mean() > 6 for part in np.array_split(errors[lo:hi], max(4, width // 32))):
                continue
            # intersect1d only reports the first occurrence of each word.
            # Check all positions before trusting an apparently unique shift.
            stride = max(1, width // 32)
            windows = np.lib.stride_tricks.sliding_window_view(left, width)
            clip = right[j + lo : j + hi : stride]
            distance = np.bitwise_count(windows[:, ::stride] ^ clip).mean(1)
            if np.any((distance < 7) & (np.abs(np.arange(len(distance)) - (i + lo)) > 12)):
                return None
            start = (i + lo) * STEP
            hits.append([start, start + duration])
    # Never choose arbitrarily between two occurrences or incompatible cuts.
    if not hits or np.ptp(hits, axis=0).max() > 1.5:
        return None
    return np.median(hits, axis=0).tolist()


def consensus(votes):
    # A fade can move acoustic edges by a few seconds. Accept only the
    # intersection, never pad across a disputed transition.
    if len(votes) < 2:
        return None
    start = max(p[0] for p in votes)
    end = min(p[1] for p in votes)
    if end - start < 10 or np.ptp(votes, axis=0).max() > min(4, 0.08 * (end - start)):
        return None
    return [start, end]


def rescue(items, cache):
    refs = [e for e in items if e["marker"]]
    # For a known opening, bound the read by the latest reference plus
    # room for a different cold open. Blind probes can search twenty minutes.
    limit = min(1200, max(600, max(e["marker"][1] for e in refs) + 120)) if len(refs) >= 2 else 1200
    missing = [dict(e, limit=limit) for e in items if not e["marker"]]
    if not missing or len(items) < 3:
        return {}
    # Start with four non-premiere episodes. If there is no shared signal,
    # avoid decoding the rest of a potentially very large season.
    missing.sort(key=lambda e: e["premiere"])
    pilots = missing[:4]
    with ThreadPoolExecutor(2) as pool:
        bank = {
            e["episode"]: words for e, words in zip(refs + pilots, pool.map(fingerprint, refs + pilots), strict=True)
        }
        found = {}
        votes = {e["episode"]: [] for e in pilots}
        for a, b in combinations(pilots, 2):
            i, j = a["episode"], b["episode"]
            if p := match(bank[i], bank[j]):
                votes[i].append(p)
                if q := match(bank[j], bank[i]):
                    votes[j].append(q)

        def locate(e, words):
            i = e["episode"]
            known = [p for r in refs if (p := match(words, bank[r["episode"]], True))]
            return consensus(known) or consensus(votes.get(i, []))

        for e in pilots:
            i = e["episode"]
            if p := locate(e, bank[i]):
                found[i] = p
        # Only the confirmed part of each pilot may vote for later episodes.
        # Matching the whole pilot can pick up an unrelated recap or studio logo.
        clips = [bank[i][round(a / STEP) : round((b - 2) / STEP)] for i, (a, b) in found.items()]
        if len(clips) >= 2 or len(refs) >= 2:
            for e, words in zip(missing[4:], pool.map(fingerprint, missing[4:]), strict=True):
                i = e["episode"]
                if not (p := locate(e, words)):
                    p = consensus([hit for clip in clips if (hit := match(words, clip, True))])
                if p:
                    found[i] = p
    # The music can fade under the following scene. Leave the last second
    # of acoustic matches for playback. Visually confirmed cuts are separate.
    found = {i: [a, b - 1] for i, (a, b) in found.items()}
    # Sparse keyframes propose candidates. Both boundaries must then match
    # continuous video in independent episodes (CUDA when available).
    if len(refs) >= 2 and len(found) < len(missing):
        result = {e["episode"]: (e["marker"], "reference", 0) for e in refs}
        targets = [e for e in missing if e["episode"] not in found]
        result.update({e["episode"]: (None, "missing", 0) for e in targets})
        verifier = SimpleNamespace(cache=Path(cache), jobs={}, stats={})
        recover(refs + targets, result, verifier, {i: str(i) for i in result}, targeted=True)
        for e in targets:
            i = e["episode"]
            if result[i][0]:
                found[i] = result[i][0]
    return found
