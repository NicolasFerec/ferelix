"""Host pressure and physical GPU inventory. Keep inference out of the API process."""

import asyncio
import json
import logging
import os
import subprocess
import sys
import tempfile
from dataclasses import replace
from importlib import import_module
from pathlib import Path
from time import monotonic

from app.services import background_process
from app.services.scan_workers import BACKGROUND_PREFIX
from app.services.transcoding.hardware import HardwareDevice

log = logging.getLogger(__name__)


def cpu_counters() -> list[tuple[float, float]]:
    """Cumulative busy/total pairs for the host and, if limited, the container."""
    if os.name == "nt":
        times = import_module("psutil").cpu_times()
        busy = times.user + times.system
        return [(busy, busy + times.idle)]
    with Path("/proc/stat").open() as stat:
        values = list(map(int, stat.readline().split()[1:9]))
    total = sum(values)
    counters = [(total - values[3] - values[4], total)]
    root = Path("/sys/fs/cgroup")
    try:
        quota, period = (root / "cpu.max").read_text().split()
        cores = len(os.sched_getaffinity(0))
        limit = min(cores, int(quota) / int(period)) if quota != "max" else cores
        usage = dict(row.split() for row in (root / "cpu.stat").read_text().splitlines())
        counters.append((int(usage["usage_usec"]) / 1e6, monotonic() * limit))
    except OSError, ValueError, KeyError, AttributeError, ZeroDivisionError:
        pass
    return counters


class Pressure:
    """Hysteresis avoids repeatedly admitting and dropping shared-memory GPUs."""

    def __init__(self):
        self.previous = []
        self.updated = 0.0
        self.high = False
        self.critical = False

    def update(self, counters):
        loads = [(b - a) / (y - x) for (a, x), (b, y) in zip(self.previous, counters, strict=False) if y > x and b >= a]
        self.previous = counters
        if loads:
            load = max(loads)
            self.high = load >= (0.60 if self.high else 0.75)
            self.critical = load >= (0.80 if self.critical else 0.92)

    async def sample(self, *, warm=True):
        if self.updated and monotonic() - self.updated < 1:
            return
        try:
            if not self.previous or monotonic() - self.updated > 5:
                self.previous = await asyncio.to_thread(cpu_counters)
                if not warm:
                    self.updated = monotonic()
                    return
                await asyncio.sleep(0.2)
            self.update(await asyncio.to_thread(cpu_counters))
        except OSError, ValueError, IndexError, ImportError:
            self.previous = []
            self.high = self.critical = False
        self.updated = monotonic()


def inventory(nvidia: bool):
    # Isolate native Vulkan initialization from the server and its playback jobs.
    with tempfile.TemporaryDirectory() as tmp:
        result = background_process.run(
            args=[
                *BACKGROUND_PREFIX,
                sys.executable,
                "-m",
                "app.services.segments.vulkan",
                "nvidia" if nvidia else "auto",
            ],
            timeout=10,
            capture_output=True,
            check=True,
            cwd=Path(__file__).parents[3],
            env=dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp),
        )
        return json.loads(result.stdout)


def identity(device):
    vendor = {"nvidia": 0x10DE, "qsv": 0x8086, "amf": 0x1002}.get(device.type)
    root = None
    if device.path:
        root = Path("/sys/class/drm") / Path(device.path).name / "device"
    elif device.pci:
        root = Path("/sys/bus/pci/devices") / device.pci
    if root:
        try:
            vendor = int((root / "vendor").read_text(), 16)
            return vendor, int((root / "device").read_text(), 16)
        except OSError, ValueError:
            pass
    return vendor, None


def bind(devices: list[HardwareDevice], adapters: list[dict]) -> list[HardwareDevice]:
    """Assign distinct Vulkan slots before policy filtering, including identical boards."""
    available = adapters.copy()
    result = []
    identities = {d.id: identity(d) for d in devices}
    # Exact PCI models before vendor-only matches. An anonymous WSL render node
    # must never borrow a known GPU already reserved by another worker.
    for d in sorted(devices, key=lambda x: (identities[x.id][1] is None, identities[x.id][0] is None)):
        vendor, model = identities[d.id]
        choices = [
            a for a in available if (vendor is None or a["vendor"] == vendor) and (model is None or a["model"] == model)
        ]
        if vendor is None and (len(choices) != 1 or sum(v is None for v, _ in identities.values()) != 1):
            continue
        if not choices:
            if d.type == "nvidia" and d.decoders:
                result.append(d)  # CUDA decode can still help without Vulkan.
            continue
        name = d.name.partition(" - ")[-1].removeprefix("NVIDIA ").lower()
        chosen = next((a for a in choices if name and name in a["name"].lower()), choices[0])
        available.remove(chosen)
        result.append(
            replace(
                d,
                integrated=d.integrated or chosen["integrated"],
                name=chosen["name"] or d.name,
                adapter=(chosen["vendor"], chosen["model"], chosen["ordinal"]),
            )
        )
    return result


class Inventory:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.snapshot = None
        self.selection = None
        self.cards: list[HardwareDevice] = []
        self.expires = 0.0

    async def refresh(self, scheduler):
        async with self.lock:
            await self._refresh(scheduler)

    async def _refresh(self, scheduler):
        devices = scheduler.hardware.devices
        if (
            devices is not self.snapshot
            or scheduler.hardware.selected_device != self.selection
            or monotonic() >= self.expires
        ):
            boards: dict[str, HardwareDevice] = {}
            for d in devices:
                if d.id == scheduler.hardware.selected_device:
                    boards[d.physical_id] = d
                if d.type in ("nvidia", "amf", "qsv", "vaapi"):
                    boards.setdefault(d.physical_id, d)
            cards = list(boards.values())
            try:
                adapters = await asyncio.to_thread(inventory, any(d.type == "nvidia" for d in cards)) if cards else []
            except OSError, ValueError, subprocess.SubprocessError:
                log.warning("Vulkan inventory unavailable, retaining CUDA decode and CPU fallback")
                adapters = []
            self.cards = await asyncio.to_thread(bind, cards, adapters)
            self.snapshot = devices
            self.selection = scheduler.hardware.selected_device
            self.expires = monotonic() + (300 if adapters else 60)
