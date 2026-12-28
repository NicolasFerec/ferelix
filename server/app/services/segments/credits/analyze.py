"""Decode and classify end credits with the fast illustrated model."""

import heapq
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from threading import Timer

from PIL import Image

from app.services import background_process

from .cues import chapters, film_start, nearby, seek_start
from .detector import describe, probability
from .inference import Predictor, classify
from .sequence import segment
from .texture import lettering, strokes


def keyframes(
    path,
    start,
    width,
    executable,
    accelerate=False,
    *,
    stop=None,
    audio=None,
    illustrated=False,
    references_only=False,
):
    """Use a file for raw RGB to avoid retaining hundreds of decoded frames in RAM."""
    height = width * 9 // 16
    resize = f"scale={width}:{height}:flags=bilinear"
    if accelerate:
        resize = f"scale_cuda={width}:{height}:format=yuv420p,hwdownload,format=yuv420p"
    selection = ["-skip_frame", "nokey"]
    if stop is not None:
        selection = ["-t", str(stop - start)]
        if references_only:
            selection.extend(["-skip_frame", "noref"])
        # Bound decoded RGB output even for an entire 780 second tail.
        step = 0.45 if stop - start <= 120 else 1.0
        if illustrated:
            # Keep the original sampler upstream. A single 1.4 s sampler
            # would shift every subsequent timestamp on fractional frame rates.
            # showinfo rounds timestamps. If rounding could affect Python's
            # 1.4 s decision, pass through this and all subsequent samples.
            resize = (
                "select='isnan(prev_selected_t)+ld(0)+"
                "if(between(t-prev_selected_t,1.398,1.402),st(0,1),"
                "gt(t-prev_selected_t,1.4))'," + resize
            )
        resize = rf"select=isnan(prev_selected_t)+gte(t-prev_selected_t\,{step})," + resize
    args = [
        executable,
        "-nostdin",
        "-hide_banner",
        "-nostats",
        "-filter_threads",
        "1",
        "-threads",
        "2",
        *(["-hwaccel", "cuda", "-hwaccel_output_format", "cuda", "-xerror"] if accelerate else []),
        *selection,
        "-ss",
        str(start),
        "-i",
        str(path.resolve()),
        "-map",
        "0:V:0",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        f"{resize},format=rgb24,trim=end_frame=900,showinfo=checksum=0",
        "-fps_mode",
        "passthrough",
        "-frames:v",
        "900",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    if audio is not None:
        # Output two independently mapped streams from the same demuxer.
        # The temporary directory is private and removed before classification.
        args.extend([
            "-map",
            "0:a:0",
            "-vn",
            "-sn",
            "-dn",
            "-ac",
            "1",
            "-ar",
            "8000",
            "-af",
            "aresample=async=1:first_pts=0",
            "-f",
            "s16le",
            str(audio),
        ])
    if (audio is not None or stop is not None) and hasattr(os, "pread"):
        yield from streamed(args, start, width, height)
        return
    with tempfile.TemporaryFile() as images:
        proc = background_process.run(args, stdout=images, stderr=subprocess.PIPE, timeout=240, check=True)
        pts = re.findall(rb"\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([\d.eE+-]+)", proc.stderr)
        size = width * height * 3
        if not pts or len(pts) * size != images.tell():
            raise ValueError("Unmatched frames and timestamps")
        for t, j in sorted((start + float(t), j) for j, t in enumerate(pts)):
            images.seek(size * j)
            yield t, Image.frombytes("RGB", (width, height), images.read(size))


def streamed(args, start, width, height):
    """Overlap feature extraction with decoding. Never seek the writer's file offset."""
    size = width * height * 3
    timestamp = re.compile(rb"\bn:\s*(\d+)\s+pts:\s*-?\d+\s+pts_time:([\d.eE+-]+)")
    with (
        tempfile.TemporaryFile() as images,
        background_process.popen(args, stdout=images, stderr=subprocess.PIPE) as proc,
    ):
        timer = Timer(240, proc.kill)
        timer.start()
        try:
            errors = bytearray()
            pending = []
            count = 0
            previous = float("-inf")

            def ready(flush=False):
                # NVDEC can return intra pictures in decode order. Reorder
                # only metadata, then read the associated RGB by index.
                nonlocal previous
                while pending and (flush or len(pending) > 16):
                    t, index = pending[0]
                    if os.fstat(images.fileno()).st_size < (index + 1) * size:
                        break
                    if t < previous:
                        raise ValueError("Video reorder limit exceeded")
                    previous = t
                    heapq.heappop(pending)
                    raw = os.pread(images.fileno(), size, index * size)
                    yield t, Image.frombytes("RGB", (width, height), raw)

            assert proc.stderr is not None
            for line in proc.stderr:
                match = timestamp.search(line)
                if not match:
                    if len(errors) < 65536:
                        errors.extend(line)
                    continue
                t = start + float(match[2])
                heapq.heappush(pending, (t, count))
                count += 1
                yield from ready()
            if proc.wait():
                raise subprocess.CalledProcessError(proc.returncode, args, stderr=bytes(errors))
            if not count or os.fstat(images.fileno()).st_size != count * size:
                raise ValueError("Unmatched frames and timestamps")
            yield from ready(True)
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()


def combined(path, start, size, executable, accelerate, summaries):
    from .acoustic import summarize

    with tempfile.TemporaryDirectory() as work:
        pcm = Path(work) / "sound.raw"
        try:
            yield from keyframes(path, start, size, executable, accelerate, audio=pcm)
        except subprocess.CalledProcessError as exc:
            if b"matches no streams" not in (exc.stderr or b""):
                raise
            yield from keyframes(path, start, size, executable, accelerate)
            return
        summaries.extend(summarize(pcm.read_bytes()))


def vector(frame, previous, model):
    fields, gray = describe(frame, previous)
    if model.get("n", 38) in (56, 72, 104):
        fields.extend(strokes(gray))
    if model.get("n") in (72, 104):
        fields.extend(lettering(gray))
    return fields, gray


def estimate(
    times,
    vectors,
    duration,
    film,
    model,
    backend="cpu",
    *,
    audio=None,
    origin=0,
    fetch=None,
    starts=None,
    predictions=None,
    gap_fetch=None,
):
    temporal, local = predictions if predictions is not None else classify(times, vectors, model, backend)
    links = transitions = ()
    if film and audio and len(vectors[0]) == 104:
        from .continuity import recover

        links, changes, transitions = recover(
            times,
            vectors,
            temporal,
            local,
            duration,
            audio,
            origin,
            fetch,
            adaptive=model.get("adaptive", False),
            gap_fetch=gap_fetch,
        )
        if starts is not None:
            starts.update(changes)
    parts = segment(
        times,
        vectors,
        temporal,
        local,
        duration,
        film,
        links=links,
        transitions=transitions,
        **model["thresholds"],
    )
    if film and audio and len(vectors[0]) == 104:
        from .continuity import illustrated

        parts = illustrated(parts, times, vectors, temporal, local, audio, origin)
    return parts


def trailing_card(end, times, vectors, duration, fetch):
    """Stop at the last confirmed plain background before a potential scene."""
    if duration - end > 45 or end not in times:
        return end
    i = times.index(end)
    if (
        i + 1 >= len(times)
        or not 3 < times[i + 1] - end <= 12
        or vectors[i][1] <= 0.85
        or vectors[i][7] <= 0.4
        or vectors[i + 1][1] >= 0.8
    ):
        return end
    confirmed = end
    try:
        for t, frame in fetch(end, min(duration, times[i + 1] + 0.5)):
            if t < end:
                continue
            hist = frame.convert("L").histogram()
            if t - confirmed > 0.8 or t >= times[i + 1] or max(hist[:25]) < 0.4 * frame.width * frame.height:
                break
            confirmed = t
    except ValueError, subprocess.SubprocessError:
        return end
    return confirmed


def confirmed_video_end(path, probe, last):
    """For a very long mux tail, require packet evidence before accepting a shorter timeline."""
    if not probe:
        return False
    result = background_process.run(
        [
            probe,
            "-v",
            "error",
            "-select_streams",
            "V:0",
            "-read_intervals",
            f"{max(0, last - 5)}%",
            "-show_entries",
            "packet=pts_time",
            "-of",
            "csv=p=0",
            str(path.resolve()),
        ],
        capture_output=True,
        check=True,
        timeout=60,
        text=True,
    )
    if result.stderr.strip():
        return False
    try:
        pts = [float(line.split(",")[0]) for line in result.stdout.splitlines() if line.strip()]
    except ValueError:
        return False
    return bool(pts) and all(t <= last + 2 for t in pts) and max(pts) >= last - 0.1


def scan(
    path,
    duration,
    film,
    model,
    executable,
    accelerate=False,
    *,
    backend="cpu",
    probe=None,
    full_window=False,
    fast_illustrated=True,
):
    hints = []
    if probe and model.get("segmenter") == "anchors":
        hints = chapters(path, probe)
    full = seek_start([], duration, film)
    chapter_start = full if full_window else seek_start(hints, duration, film)
    start = film_start(hints, duration, full) if film and not full_window and model.get("n") == 104 else chapter_start
    original_duration = duration

    def retry(engine):
        return scan(
            path,
            original_duration,
            film,
            model,
            executable,
            accelerate,
            backend=engine,
            probe=probe,
            full_window=True,
            fast_illustrated=fast_illustrated,
        )

    def truncated(t, row):
        return (
            start > full
            and model.get("visual")
            and t - start < (35 if film else 10)
            and probability(row[:72], model["visual"]["frame"]) > 0.8
        )

    size = int(model["input"])
    window = _read_window(path, start, size, executable, accelerate, duration, model, probe, truncated)
    if window is None:
        return retry(backend)
    times, vectors, summaries, last, duration = window

    def inspect(a, b):
        return keyframes(path, a, 192, executable or "ffmpeg", accelerate, stop=b)

    def inspect_gap(a, b):
        return keyframes(
            path,
            a,
            192,
            executable or "ffmpeg",
            accelerate,
            stop=b,
            references_only=True,
        )

    worker = None
    predictions = None
    if film and model.get("adaptive") and model.get("segmenter") == "anchors" and len(vectors[0]) == 104 and summaries:
        worker = backend if isinstance(backend, Predictor) else Predictor(model, backend)
        predictions = classify(times, vectors, model, worker)
    starts = {}
    parts = estimate(
        times,
        vectors,
        duration,
        film,
        model,
        backend,
        audio=summaries,
        origin=start,
        fetch=inspect,
        starts=starts,
        gap_fetch=inspect_gap if worker else None,
        predictions=predictions,
    )
    if start > full and (
        not parts
        or (film and parts[0][0] - start < 45)
        or (last < duration and any(truncated(t, row) for t, row in zip(times, vectors, strict=True) if t > last))
    ):
        return retry(worker or backend)
    if hints and parts:
        parts = nearby(parts, hints, times, vectors)
    if starts:
        parts = [(starts.get(a, a), b) for a, b in parts]
    if parts and model.get("segmenter") == "anchors" and len(vectors[0]) == 104:
        from .continuity import trim_prologue

        parts = trim_prologue(parts, times, vectors)

    if not film or model.get("segmenter") != "anchors" or not parts:
        return parts

    def dense(a, b, *, illustrated=False):
        return keyframes(
            path,
            a,
            size,
            executable or "ffmpeg",
            accelerate,
            stop=b,
            illustrated=illustrated,
            references_only=illustrated and fast_illustrated,
        )

    return _refine_film(parts, times, vectors, summaries, start, duration, dense, worker, predictions)


def _read_window(path, start, size, executable, accelerate, duration, model, probe, truncated):
    summaries = []
    frames = combined(path, start, size, executable, accelerate, summaries)
    times = []
    vectors = []
    previous = None
    for t, frame in frames:
        if t < start or t > duration or (times and t - times[-1] < 1.7):
            continue
        fields, previous = vector(frame, previous, model)
        # An early title card already forces a full scan. Stop decoding
        # the shortened window before reopening the same file.
        if truncated(t, fields):
            if hasattr(frames, "close"):
                frames.close()
            return None
        times.append(t)
        vectors.append(fields)
    # Long GOPs may leave no keyframe near EOF. Verify the missing
    # tail instead of extending a prediction over unseen material.
    last = times[-1] if times else start
    if duration - last > 20 and ((times and duration - last <= 120) or model.get("segmenter") == "anchors"):
        for t, frame in keyframes(path, last, size, executable or "ffmpeg", accelerate, stop=duration):
            if t < last or t > duration or (times and t - times[-1] < 1.7):
                continue
            fields, previous = vector(frame, previous, model)
            times.append(t)
            vectors.append(fields)
    if not times or duration - times[-1] > 20:
        # Some muxes have a longer audio timeline. Retain only intervals
        # supported by actual pictures. Never extend into the unseen tail.
        if not (
            model.get("segmenter") == "anchors"
            and len(times) >= 10
            and (duration - times[-1] <= 120 or confirmed_video_end(path, probe, times[-1]))
        ):
            raise ValueError("Incomplete end of video")
        duration = times[-1]
    if model.get("n") == 104:
        from .acoustic import aligned

        if model.get("visual") and (not summaries or times[-1] - start >= len(summaries) + 1):
            print("Incomplete audio coverage, using visual predictions", file=sys.stderr)
        else:
            sound = aligned(times, start, summaries)
            vectors = [row + audio for row, audio in zip(vectors, sound, strict=True)]

    return times, vectors, summaries, last, duration


def _refine_film(parts, times, vectors, summaries, start, duration, dense, worker, predictions):
    a, b = parts[-1]
    parts[-1] = (a, trailing_card(b, times, vectors, duration, dense))
    if len(vectors[0]) == 104:
        from .continuity import protect_scene

        parts = protect_scene(parts, times, vectors, duration)
        if parts and worker is not None:
            from .adaptive import refine_film

            parts = refine_film(
                parts,
                times,
                vectors,
                summaries,
                start,
                worker,
                lambda a, b: dense(a, b, illustrated=True),
                vector,
                predictions=predictions,
            )
    return parts
