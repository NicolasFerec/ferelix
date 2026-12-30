"""Persistent, hardware-specific FFmpeg probe results. All I/O runs off the event loop."""

import glob
import hashlib
import logging
import os
import platform
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel

from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice
from app.services.transcoding.hdr import HdrPipeline
from app.services.transcoding.profiles import probe_profiles
from app.services.transcoding.scheduling import Scheduler

logger = logging.getLogger(__name__)


class ProbeResults(BaseModel):
    # JSON object keys cannot represent the tuple keys of the HDR and SDR matrices.
    devices: list[HardwareDevice]
    hdr: list[tuple[str, str, str, HdrPipeline]]
    profiles: list[tuple[str, str, str, int, str]]
    warnings: list[str]

    @classmethod
    def measure(cls, ffmpeg: str) -> ProbeResults:
        hardware = HardwareAcceleration(ffmpeg)
        hardware.detect()
        scheduler = Scheduler(hardware)
        probe_profiles(scheduler)
        return cls(
            devices=[replace(d, hdr={}) for d in hardware.devices],
            hdr=[(d.id, *key, graph) for d in hardware.devices for key, graph in d.hdr.items()],
            profiles=[(*key, path) for key, path in scheduler.profiles.items()],
            warnings=hardware.warnings,
        )

    def apply(self, scheduler: Scheduler) -> None:
        for device in self.devices:
            device.hdr = {(codec, transfer): graph for uid, codec, transfer, graph in self.hdr if uid == device.id}
        scheduler.hardware.devices = self.devices
        scheduler.hardware.warnings = self.warnings
        scheduler.hardware._detected = True
        scheduler.profiles = {(uid, codec, profile, depth): path for uid, codec, profile, depth, path in self.profiles}
        scheduler.sampled = -1e9


class CacheEntry(BaseModel):
    fingerprint: str
    results: ProbeResults


def _query(*args: str) -> bytes:
    return subprocess.run(args, check=True, capture_output=True, timeout=5).stdout


def fingerprint(ffmpeg: str) -> str:
    digest = hashlib.sha256(platform.release().encode())
    for name in ("hardware", "hdr", "profiles", "commands", "scheduling", "codecs", "probe_cache"):
        digest.update(Path(__file__).with_name(f"{name}.py").read_bytes())
    for binary in (
        ffmpeg,
        str(Path(ffmpeg).with_name("ffprobe.exe" if Path(ffmpeg).suffix.lower() == ".exe" else "ffprobe")),
    ):
        path = Path(shutil.which(binary) or binary).resolve(strict=True)
        digest.update(str(path).encode())
        digest.update(_query(str(path), "-version"))
        with path.open("rb") as stream:
            digest.update(hashlib.file_digest(stream, "sha256").digest())

    for key in (
        "CUDA_VISIBLE_DEVICES",
        "NVIDIA_VISIBLE_DEVICES",
        "NVIDIA_DRIVER_CAPABILITIES",
        "LIBVA_DRIVER_NAME",
        "GALLIUM_DRIVER",
        "MESA_D3D12_DEFAULT_ADAPTER_NAME",
    ):
        digest.update(repr((key, os.getenv(key))).encode())
    if shutil.which("nvidia-smi") or Path("/dev/nvidiactl").exists():
        digest.update(_query("nvidia-smi", "--query-gpu=index,uuid,pci.bus_id,driver_version", "--format=csv,noheader"))
    if os.name == "nt":
        digest.update(
            _query(
                "powershell.exe",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_VideoController | Select-Object Name,PNPDeviceID,DriverVersion | ConvertTo-Json -Compress",
            )
        )
    nodes = sorted(Path("/dev/dri").glob("renderD*"))
    for node in nodes:
        device = Path("/sys/class/drm") / node.name / "device"
        digest.update(repr((str(node), os.access(node, os.R_OK | os.W_OK))).encode())
        digest.update((device / "uevent").read_bytes())
        module = device / "driver/module"
        for name in ("version", "srcversion"):
            if (module / name).exists():
                digest.update((module / name).read_bytes())
    if nodes:
        directories = ["/usr/lib/*/dri", "/usr/lib64/dri", "/usr/lib/dri", "/usr/lib/jellyfin-ffmpeg/lib/dri"]
        if custom := os.getenv("LIBVA_DRIVERS_PATH"):
            directories.extend(custom.split(os.pathsep))
        for directory in directories:
            for driver in sorted(glob.glob(f"{directory}/*_drv_video.so")):
                info = Path(driver).stat()
                digest.update(repr((driver, info.st_size, info.st_mtime_ns)).encode())
    return digest.hexdigest()


def load_or_probe(ffmpeg: str, refresh: bool) -> ProbeResults:
    path = Path(os.getenv("FERELIX_GPU_CACHE", "~/.cache/ferelix/gpu.json")).expanduser()
    try:
        key = fingerprint(ffmpeg)
    except OSError, subprocess.SubprocessError:
        logger.warning("Cannot identify GPU environment, probing without cache", exc_info=True)
        return ProbeResults.measure(ffmpeg)
    if not refresh and path.is_file():
        try:
            entry = CacheEntry.model_validate_json(path.read_bytes())
            if entry.fingerprint == key:
                logger.info("Using cached GPU capabilities")
                return entry.results
        except OSError, ValueError:
            logger.warning("Ignoring unreadable GPU cache", exc_info=True)

    results = ProbeResults.measure(ffmpeg)
    try:
        if results.warnings or not any(device.available for device in results.devices):
            # Do not persist a transient failure to access the GPU.
            path.unlink(missing_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            data = CacheEntry(fingerprint=key, results=results).model_dump_json()
            with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as tmp:
                tmp.write(data.encode())
                tmp.close()
                os.replace(tmp.name, path)
    except OSError, ValueError:
        logger.warning("Could not save GPU capabilities", exc_info=True)
    return results
