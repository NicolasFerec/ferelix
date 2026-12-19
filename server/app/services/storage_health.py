"""Small, bounded storage checks for server-owned paths only."""

import ctypes
import os
import shutil
import stat
import struct
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.database import engine
from app.services.thumbnails import DEFAULT_THUMBNAIL_DIR

type Role = Literal["server", "database", "metadata", "thumbnails", "transcode"]
type Medium = Literal["rotating", "solid", "unknown"]
MIN_FREE = 64 * 1024**2
SAMPLE_TTL = 900
_lock = threading.Lock()
_samples: dict[int, tuple[float, int | None]] = {}


class StorageVolume(BaseModel):
    locations: dict[Role, str]
    total: int | None
    free: int | None
    medium: Medium
    iops: int | None
    slow: bool


def locations(transcode: Path) -> dict[Role, Path]:
    result: dict[Role, Path] = {
        "server": Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2],
        "metadata": Path(os.environ.get("FERELIX_METADATA_DIR", "./metadata")),
        "thumbnails": Path(os.environ.get("FERELIX_THUMBNAIL_DIR", DEFAULT_THUMBNAIL_DIR)),
        "transcode": transcode,
    }
    db = engine.url.database
    if engine.url.get_backend_name() == "sqlite" and db and db != ":memory:" and not db.startswith("file:"):
        result["database"] = Path(db).parent
    return result


def windows_medium(folder: Path) -> Medium:
    # Query the volume without requesting read/write access. Mounted directories
    # and UNC shares may not refer to the drive letter's physical disk.
    if sys.platform != "win32":
        return "unknown"
    kernel = ctypes.WinDLL("kernel32")
    root = ctypes.create_unicode_buffer(32768)
    if not kernel.GetVolumePathNameW(str(folder), root, len(root)) or len(root.value) != 3 or root.value[1] != ":":
        return "unknown"
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW("\\\\.\\" + root.value[:2], 0, 3, None, 3, 0, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        return "unknown"
    try:
        # IOCTL_STORAGE_QUERY_PROPERTY, StorageDeviceSeekPenaltyProperty.
        query = struct.pack("<III", 7, 0, 0)
        descriptor = ctypes.create_string_buffer(12)
        count = ctypes.c_uint32()
        if (
            kernel.DeviceIoControl(
                ctypes.c_void_p(handle),
                0x2D1400,
                query,
                len(query),
                descriptor,
                len(descriptor),
                ctypes.byref(count),
                None,
            )
            and count.value >= 9
        ):
            return "rotating" if descriptor.raw[8] else "solid"
        return "unknown"
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def medium(folder: Path, device: int) -> Medium:
    try:
        if sys.platform == "win32":
            return windows_medium(folder)
        if sys.platform == "linux":
            block = Path(f"/sys/dev/block/{os.major(device)}:{os.minor(device)}").resolve(strict=True)
            if (block / "partition").exists():
                block = block.parent
            if "virtual" not in block.parts:
                value = (block / "queue/rotational").read_text().strip()
                if value in ("0", "1"):
                    return "rotating" if value == "1" else "solid"
    except OSError:
        pass
    return "unknown"


def sample(directory: Path) -> int:
    # One outstanding 4 KiB write at a time. Include durability, not file creation.
    payload = os.urandom(4096)
    with tempfile.TemporaryFile(dir=directory, prefix=".ferelix-probe-", buffering=0) as stream:
        start = time.perf_counter()
        completed = 0
        elapsed = 0.0
        for completed in range(1, 33):
            stream.seek(((completed * 13) % 32) * 4096)
            if stream.write(payload) != len(payload):
                raise OSError("Short storage probe write")
            os.fsync(stream.fileno())
            elapsed = time.perf_counter() - start
            if elapsed >= 0.5:
                break
        return round(completed / max(elapsed, 1e-9))


def measurement(device: int, folders: list[Path], free: int, run: bool) -> int | None:
    with _lock:
        now = time.monotonic()
        if device in _samples and now - _samples[device][0] < SAMPLE_TTL:
            return _samples[device][1]
        if not run or free < MIN_FREE:
            return None
        for directory in folders:
            try:
                result = sample(directory)
            except OSError:
                continue
            _samples[device] = (now, result)
            return result
        _samples[device] = (now, None)
        return None


def existing_folder(path: Path) -> tuple[Path, int]:
    for candidate in (path, *path.parents):
        try:
            info = candidate.stat()
        except FileNotFoundError:
            continue
        if not stat.S_ISDIR(info.st_mode):
            raise NotADirectoryError
        return candidate, info.st_dev
    raise FileNotFoundError


def storage_health(transcode: Path, *, run: bool = False) -> list[StorageVolume]:
    volumes: list[StorageVolume] = []
    groups: dict[int, dict[Role, tuple[str, Path]]] = {}
    for role, location in locations(transcode).items():
        try:
            path = location.resolve()
            folder, device = existing_folder(path)
            groups.setdefault(device, {})[role] = (str(path), folder)
        except OSError, RuntimeError:
            volumes.append(
                StorageVolume(
                    locations={role: str(location)}, total=None, free=None, medium="unknown", iops=None, slow=False
                )
            )
    for device, entries in groups.items():
        paths: dict[Role, str] = {role: item[0] for role, item in entries.items()}
        # Prefer data/cache directories over the application directory, which can be read-only.
        folders = list(dict.fromkeys(item[1] for item in reversed(entries.values())))
        disk_type = medium(folders[0], device)
        total = free = iops = None
        try:
            usage = shutil.disk_usage(folders[0])
            total, free = usage.total, usage.free
            iops = measurement(device, folders, free, run)
        except OSError:
            pass
        volumes.append(
            StorageVolume(
                locations=paths,
                total=total,
                free=free,
                medium=disk_type,
                iops=iops,
                slow=disk_type == "rotating" or (iops is not None and iops < 100),
            )
        )
    return volumes
