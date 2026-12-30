"""Isolate blocking decoding and inference from the playback event loop."""

import json
import os
import subprocess
import sys
from pathlib import Path

from ..vulkan import configure_headless, report_fallback
from .analyze import scan


def detect(path: Path, duration: float, film: bool, device: str):
    if device in ("nvidia", "compute"):
        configure_headless()
    model = json.loads(Path(__file__).with_name("illustrated.json").read_text())
    executable = os.getenv("FERELIX_FFMPEG_PATH", "ffmpeg")
    probe = Path(executable).with_name("ffprobe" + Path(executable).suffix)

    def run(target):
        return scan(
            path,
            duration,
            film,
            model,
            executable,
            accelerate=target == "nvidia",
            backend="cpu" if target == "cpu" or os.getenv("FERELIX_ANALYSIS_ADAPTER") == "null" else "auto",
            probe=str(probe),
            fast_illustrated=True,
        )

    try:
        return run(device)
    except subprocess.SubprocessError, ValueError, RuntimeError, OSError:
        if device == "cpu":
            raise
        result = run("cpu")
        report_fallback()
        return result


if __name__ == "__main__":
    _, name, seconds, kind, backend = sys.argv
    print(json.dumps(detect(Path(name), float(seconds), kind == "film", backend), allow_nan=False))
