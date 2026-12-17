"""Best-effort hardware telemetry. Missing readings are not zeroes."""

import math
import subprocess
from pathlib import Path

from pydantic import BaseModel


class Reading(BaseModel):
    busy: float | None = None
    free_mb: float | None = None
    watts: float | None = None
    sessions: int | None = None
    sleeping: bool = False
    offline: bool = False


def number(value: str) -> float | None:
    try:
        n = float(value)
        return n if math.isfinite(n) and n >= 0 else None
    except ValueError:
        return None


def read(path: Path) -> str:
    try:
        return path.read_text().strip()
    except OSError:
        return ""


def nvidia(fields: str, ids: str = "") -> list[list[str]]:
    try:
        output = subprocess.run(
            ["nvidia-smi", *(["--id=" + ids] if ids else []), "--query-gpu=" + fields, "--format=csv,noheader,nounits"],
            timeout=2,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except OSError, subprocess.SubprocessError:
        return []
    return [
        [x.strip() for x in line.split(",")] for line in output.splitlines() if line.count(",") == fields.count(",")
    ]


def nvidia_boards() -> dict[str, tuple[str, float | None]]:
    rows = nvidia("uuid,pci.bus_id,power.default_limit")
    if not rows:
        rows = [[*row, "N/A"] for row in nvidia("uuid,pci.bus_id")]
    return {"nvidia:" + uuid: (slot.lower()[-12:], number(watts)) for uuid, slot, watts in rows}


def drm_power_limit(node: Path) -> float | None:
    for root in (Path("/sys/class/drm") / node.name / "device/hwmon").glob("hwmon*"):
        if value := number(read(root / "power1_cap_default") or read(root / "power1_cap")):
            return value / 1e6
    return None


def sample(devices: list[tuple[str, str, str | None]]) -> dict[str, Reading]:
    result: dict[str, Reading] = {}
    nv = {}
    for key, device, path in devices:
        root = Path("/sys/bus/pci/devices") / key if ":" in key and "/" not in key else None
        r = result.setdefault(key, Reading())
        if root and read(root / "power/runtime_status") == "suspended":
            r.sleeping = True
            continue
        if device.startswith("nvidia:"):
            nv[device.split(":", 1)[1]] = key
        if not path:
            continue
        if not Path(path).exists():
            r.offline = True
            continue
        sys = Path("/sys/class/drm") / Path(path).name / "device"
        r.busy = number(read(sys / "gpu_busy_percent"))
        total, used = (number(read(sys / f"mem_info_vram_{name}")) for name in ("total", "used"))
        if total and used is not None:
            r.free_mb = max(0, total - used) / 1048576
        for hw in sys.glob("hwmon/hwmon*"):
            power = number(read(hw / "power1_average") or read(hw / "power1_input"))
            if power is not None:
                r.watts = power / 1e6
                break
    if nv:
        # Restrict polling to awake cards. Some drivers lack the session counter.
        fields = "index,uuid,utilization.gpu,utilization.encoder,utilization.decoder,memory.free,power.draw"
        ids = ",".join(nv)
        rows = nvidia(fields + ",encoder.stats.sessionCount", ids)
        if not rows:
            rows = [[*row, "N/A"] for row in nvidia(fields, ids)]
        for index, uuid, gpu, enc, dec, free, watts, sessions in rows:
            key = nv.get(uuid) or nv.get(index)
            if key:
                count = number(sessions)
                result[key] = Reading(
                    busy=max((x for x in map(number, (gpu, enc, dec)) if x is not None), default=None),
                    free_mb=number(free),
                    watts=number(watts),
                    sessions=int(count) if count is not None else None,
                )
    return result
