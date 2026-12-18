"""Hysteresis for bounded HLS encoding ahead of the viewer's playhead."""

import asyncio
import contextlib
import os
import signal
from dataclasses import dataclass, field
from importlib import import_module
from time import monotonic


def pause_encoder(process: asyncio.subprocess.Process, pause: bool) -> None:
    if os.name == "nt":
        psutil = import_module("psutil")
        try:
            child = psutil.Process(process.pid)
            if pause:
                child.suspend()
            else:
                child.resume()
        except psutil.Error as error:
            raise ProcessLookupError from error
    else:
        process.send_signal(signal.SIGSTOP if pause else signal.SIGCONT)


@dataclass(slots=True)
class PlaybackBuffer:
    session_id: str
    generation: int = 0
    start_time: float = 0.0
    position: float = 0.0
    encoded_duration: float = 0.0
    paused: bool = False
    ready: bool = True
    moving: bool = False
    high_water: float = 120.0
    low_water: float = 60.0
    position_at: float = field(default_factory=monotonic)

    def can_switch(self, boundary: float) -> bool:
        # The last heartbeat can already be several seconds old. Leave at
        # least four seconds of published media even as the viewer advances.
        return boundary - self.position - (monotonic() - self.position_at) >= 4

    @property
    def ahead_seconds(self) -> float:
        return max(0.0, self.start_time + self.encoded_duration - self.position)

    def reconcile(self, process: asyncio.subprocess.Process) -> bool:
        """Pause/resume all FFmpeg threads; return whether its state changed."""
        if self.moving or not self.ready or os.name not in {"posix", "nt"} or process.returncode is not None:
            return False
        should_pause = self.ahead_seconds >= self.high_water
        should_resume = self.ahead_seconds <= self.low_water
        if (not self.paused and should_pause) or (self.paused and should_resume):
            try:
                pause_encoder(process, not self.paused)
            except ProcessLookupError:
                return False
            self.paused = not self.paused
            return True
        return False


def resume_before_stop(process: asyncio.subprocess.Process) -> None:
    """A stopped encoder cannot read quit or handle SIGTERM until resumed."""
    if os.name in {"posix", "nt"} and process.returncode is None:
        with contextlib.suppress(ProcessLookupError):
            pause_encoder(process, False)
