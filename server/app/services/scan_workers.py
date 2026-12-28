"""One adjustable CPU budget for all libraries and thumbnail requests."""

import asyncio
import os
import shutil
import sys
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any


def _read(name: str) -> str:
    try:
        return Path(name).read_text().strip()
    except OSError:
        return ""


@lru_cache(maxsize=1)
def automatic_workers() -> int:
    available = getattr(os, "sched_getaffinity", lambda _: set(range(os.process_cpu_count() or 1)))(0)
    # Do not count SMT siblings twice. Respect an explicit affinity entirely inside an isolated set.
    isolated = set()
    for part in _read("/sys/devices/system/cpu/isolated").split(","):
        a, _, b = part.partition("-")
        if a.isdigit():
            isolated.update(range(int(a), int(b or a) + 1))
    available = available - isolated or available
    cores = len({_read(f"/sys/devices/system/cpu/cpu{i}/topology/thread_siblings_list") or str(i) for i in available})
    quota = _read("/sys/fs/cgroup/cpu.max").split()
    if len(quota) == 2 and quota[0].isdigit() and int(quota[1]):
        cores = min(cores, max(1, int(quota[0]) // int(quota[1])))
    return min(8, cores if cores <= 2 else max(2, cores // 2)) or 1


# nice applies to subprocesses only. Never change the API server's scheduling priority.
_nice = shutil.which("nice") if os.name == "posix" else None
# Best effort in containers that restrict ioprio_set. Child FFmpeg processes
# inherit the worker's idle I/O class, including the intro recovery pass.
_ionice = shutil.which("ionice") if sys.platform == "linux" else None
BACKGROUND_PREFIX = ((_ionice, "-t", "-c", "3") if _ionice else ()) + ((_nice, "-n", "10") if _nice else ())


class VideoBudget:
    def __init__(self) -> None:
        self.configured = automatic_workers()
        self.playing = False
        self.playback_revision = 0
        self.active = 0
        self.changed = asyncio.Event()
        self.changed.set()

    @property
    def limit(self) -> int:
        return max(1, self.configured // 2) if self.playing else self.configured

    def playback(self, active: bool) -> None:
        self.playback_revision += 1
        if active != self.playing:
            self.playing = active
            self.changed.set()

    async def wait_for_idle(self, cancelled: Callable[[], bool] | None = None) -> None:
        """Yield between background batches without taking a worker or a database lock."""
        while self.playing and not (cancelled and cancelled()):
            await asyncio.sleep(0.5)

    def configure(self, workers: int) -> None:
        self.configured = workers or automatic_workers()
        self.changed.set()

    async def run[T](self, fn: Callable[..., T], *args: Any) -> T:
        while self.active >= self.limit:
            self.changed.clear()
            await self.changed.wait()
        self.active += 1
        # A cancelled HTTP request doesn't stop an in-flight subprocess.
        task = asyncio.create_task(asyncio.to_thread(fn, *args))
        try:
            return await asyncio.shield(task)
        finally:
            try:
                if not task.done():
                    await task
            finally:
                self.active -= 1
                self.changed.set()


video_budget = VideoBudget()


# Each scan owns its marker, including overlapping scans of different roots.
indexing: set[object] = set()
# A short, bounded list of recently opened titles. Never enqueue new refreshes on GET.
requested_items: dict[int, float] = {}


def prioritize_item(item_id: int) -> None:
    requested_items.pop(item_id, None)
    if len(requested_items) >= 16:
        requested_items.pop(next(iter(requested_items)))
    requested_items[item_id] = asyncio.get_running_loop().time() + 60


def recent_items() -> list[int]:
    now = asyncio.get_running_loop().time()
    return [key for key, until in reversed(requested_items.items()) if until > now]
