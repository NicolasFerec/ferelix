"""Integration with the native Windows host. No Windows imports on Docker/Linux."""

import asyncio
import hashlib
import json
import logging
import os
import threading
import uuid
from importlib import import_module
from pathlib import Path, PureWindowsPath
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr
from starlette.requests import HTTPConnection

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/windows")
_lock = threading.Lock()


def data_root() -> Path:
    if os.name != "nt" or not (root := os.getenv("FERELIX_WINDOWS_DATA")):
        raise HTTPException(404, "Native Windows installation required")
    return Path(root)


def local(request: HTTPConnection) -> bool:
    return bool(
        request.client
        and request.client.host in {"127.0.0.1", "::1"}
        and request.url.hostname in {"localhost", "127.0.0.1", "::1"}
        and not any(
            h in request.headers
            for h in ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip")
        )
    )


class WindowsSettings(BaseModel):
    automatic: bool = True
    channel: Literal["latest", "preview", "rolling"] = "latest"


def read_settings(saved: dict, version: str) -> WindowsSettings:
    if not saved:
        if "-rolling." in version:
            return WindowsSettings(channel="rolling")
        return WindowsSettings(channel="preview" if "-" in version else "latest")
    # Existing installations used a single include-previews flag.
    return WindowsSettings.model_validate({"channel": "preview" if saved.get("preview") else "latest", **saved})


class WindowsStatus(WindowsSettings):
    version: str
    local_access: bool
    status: str = "unchecked"
    checkedAt: str | None = None
    available: str | None = None
    notes: str | None = None
    size: int | None = None


def write_private(path: Path, content: bytes):
    tmp = path.with_suffix("." + uuid.uuid4().hex)
    try:
        tmp.write_bytes(content)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


@router.get("")
def windows_status(request: Request) -> WindowsStatus | None:
    if not os.getenv("FERELIX_WINDOWS_DATA") or os.name != "nt":
        return None
    config = data_root() / "config/updates.json"
    version = os.getenv("FERELIX_WINDOWS_VERSION") or os.getenv("FERELIX_REF", "").removeprefix("refs/tags/server/v")
    saved = json.loads(config.read_bytes()) if config.exists() else {}
    settings = read_settings(saved, version)
    request_id = saved.get("request")
    state = Path(os.environ["FERELIX_UPDATE_STATE"])
    result: dict = json.loads(state.read_bytes()) if state.exists() else {}
    if request_id and request_id != result.get("request"):
        result = {"status": "checking"}
    return WindowsStatus(version=version, local_access=local(request), **settings.model_dump(), **result)


@router.put("")
def configure_updates(options: WindowsSettings, check: bool = False, install: bool = False) -> None:
    config = data_root() / "config/updates.json"
    # Invalidate the previous result even when a client saves a channel without requesting a check.
    saved = json.loads(config.read_bytes()) if config.exists() else {}
    changed = options != read_settings(saved, os.getenv("FERELIX_WINDOWS_VERSION", ""))
    if not (check or install or changed):
        return
    payload = {**options.model_dump(), "request": uuid.uuid4().hex, "install": install and not changed}
    write_private(config, json.dumps(payload).encode())


class Share(BaseModel):
    path: str = Field(max_length=2048)
    username: str = Field(max_length=256)
    password: SecretStr


def share_root(value: str) -> str:
    path = PureWindowsPath(value)
    if (
        not path.drive.startswith("\\\\")
        or path.drive.startswith(("\\\\?", "\\\\."))
        or len(path.drive.split("\\")) != 4
        or ".." in path.parts
        or not path.is_absolute()
    ):
        raise ValueError("Invalid UNC path")
    return path.drive


def connect(share: Share, save: bool) -> None:
    root = share_root(share.path)
    network = import_module("win32wnet")
    resource = network.NETRESOURCE()
    resource.dwType = 1  # RESOURCETYPE_DISK
    resource.lpRemoteName = root
    with _lock:
        network.WNetAddConnection2(resource, share.password.get_secret_value() or None, share.username or None, 4)
        if not Path(share.path).is_dir():
            raise OSError("Share unavailable")
        if save:
            credentials = json.dumps([root, share.username, share.password.get_secret_value()]).encode()
            encrypted = import_module("win32crypt").CryptProtectData(credentials, "Ferelix", None, None, None, 1)
            key = hashlib.sha256(root.casefold().encode()).hexdigest()
            write_private(data_root() / "config" / f"{key}.smb", encrypted)


@router.post("/shares")
def connect_share(request: Request, share: Share, save: bool = False) -> None:
    data_root()
    if not local(request):
        raise HTTPException(403, "Use the server's local interface")
    try:
        connect(share, save)
    except Exception:  # ruff: ignore[catch-exception-or-base-exception] - never expose native credential errors
        raise HTTPException(422, "Unable to connect to the requested share") from None


def restore_connections() -> None:
    for secret in (data_root() / "config").glob("*.smb"):
        try:
            _, clear = import_module("win32crypt").CryptUnprotectData(secret.read_bytes(), None, None, None, 1)
            path, user, password = json.loads(clear)
            connect(Share(path=path, username=user, password=SecretStr(password)), False)
        except Exception:  # ruff: ignore[catch-exception-or-base-exception] - never expose native credential errors
            logger.warning("NAS unavailable, will retry (%s)", secret.stem[:8])


async def reconnect():
    while True:
        await asyncio.to_thread(restore_connections)
        await asyncio.sleep(120)
