"""Read the real service startup policy and change only that policy."""

import os
import socket
import subprocess
import sys
import time
from importlib import import_module

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StrictBool

router = APIRouter(prefix="/startup")


class Startup(BaseModel):
    enabled: StrictBool


def linux_startup(enabled: bool | None) -> bool:
    if enabled is not None:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(10)
            connection.connect("/run/ferelix-startup.sock")
            connection.sendall(b"enable\n" if enabled else b"disable\n")
            if connection.recv(1) != b"1":
                raise OSError("Startup policy change failed")
    result = subprocess.run(
        ["/usr/bin/systemctl", "is-enabled", "ferelix.service"], check=False, capture_output=True, timeout=5, text=True
    )
    state = result.stdout.strip()
    if state not in {"enabled", "disabled"}:
        raise OSError("Unknown systemd unit state")
    return state == "enabled"


def windows_startup(enabled: bool | None) -> bool:
    if sys.platform != "win32":
        raise OSError("Windows service required")
    registry = import_module("winreg")
    with registry.OpenKey(registry.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\Ferelix") as key:
        if enabled is not None:
            # Only these two fixed actions are executable by the service account.
            mode = "auto" if enabled else "demand"
            subprocess.run(
                [os.path.join(os.environ["SYSTEMROOT"], "System32", "schtasks.exe"), "/Run", "/TN", f"Ferelix {mode}"],
                timeout=5,
                check=True,
                capture_output=True,
            )
        deadline = time.monotonic() + 8
        while True:
            start = registry.QueryValueEx(key, "Start")[0]
            if start not in (2, 3):
                raise OSError("Unknown Windows service startup mode")
            if enabled is None or enabled == (start == 2) or time.monotonic() >= deadline:
                return start == 2
            time.sleep(0.1)


def startup(enabled: bool | None = None) -> Startup | None:
    if sys.platform == "win32" and os.getenv("FERELIX_WINDOWS_DATA"):
        configure = windows_startup
    elif sys.platform == "linux" and os.getenv("FERELIX_SYSTEMD") == "1":
        configure = linux_startup
    elif enabled is None:
        return None
    else:
        raise HTTPException(404, "Native installation required")
    try:
        actual = configure(enabled)
        if enabled is not None and actual != enabled:
            raise OSError("Service startup policy did not change")
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(503, "Service startup policy unavailable") from exc
    return Startup(enabled=actual)


@router.get("")
def get_startup() -> Startup | None:
    return startup()


@router.put("")
def set_startup(policy: Startup) -> Startup:
    result = startup(policy.enabled)
    assert result is not None
    return result
