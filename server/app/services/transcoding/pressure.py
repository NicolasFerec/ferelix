"""Small, read-only resource probes for the HLS output volume and Linux memory."""

import os
import shutil
from contextlib import suppress
from importlib import import_module
from pathlib import Path

_MIB = 1024**2
_MEMINFO = Path("/proc/meminfo")
_CGROUP = Path("/sys/fs/cgroup")


def _low(available: int, total: int, cap: int) -> bool:
    return total > 0 and available <= min(total // 20, cap)


def resource_pressure(directory: Path) -> str | None:
    """Missing platform metrics should never prevent a stream from starting."""
    with suppress(OSError):
        usage = shutil.disk_usage(directory)
        if _low(usage.free, usage.total, 2048 * _MIB):
            return "transcode volume"

    if os.name == "nt":
        with suppress(OSError):
            ram = import_module("psutil").virtual_memory()
            if _low(ram.available, ram.total, 512 * _MIB):
                return "system memory"
        return None

    with suppress(OSError, KeyError, ValueError, IndexError):
        memory = {
            line.split(":")[0]: int(line.split()[1]) * 1024
            for line in _MEMINFO.read_text().splitlines()
            if line.startswith(("MemTotal:", "MemAvailable:"))
        }
        if _low(memory["MemAvailable"], memory["MemTotal"], 512 * _MIB):
            return "system memory"

    with suppress(OSError, ValueError):
        limit = int((_CGROUP / "memory.max").read_text())
        used = int((_CGROUP / "memory.current").read_text())
        # Reclaimable file cache is charged to the cgroup, unlike MemAvailable.
        with suppress(OSError, ValueError):
            for line in (_CGROUP / "memory.stat").read_text().splitlines():
                if line.startswith("inactive_file "):
                    used -= int(line.removeprefix("inactive_file "))
                    break
        if _low(limit - used, limit, 512 * _MIB):
            return "container memory"
    return None
