"""Scheduled updater. Settings may request an update but cannot choose its source."""

import json
import os
import subprocess
import time
from datetime import UTC, datetime
from urllib.parse import quote
from urllib.request import Request, urlopen

import win32service

from . import install
from . import system as host
from .release import (
    InstallerParts,
    is_upgrade,
    match_release,
    requires_authenticode,
    valid,
    verify,
    version_key,
)

REPO = "NicolasFerec/ferelix-server"
CACHE = host.ROOT / "updates"
STATE = CACHE / "status.json"
SETTINGS = host.DATA / "config/updates.json"


def read(path):
    return json.loads(path.read_bytes()) if path.exists() else {}


def get(url):
    return urlopen(
        Request(url, headers={"User-Agent": "Ferelix-Updater/1"}), timeout=600
    )


def newest(current, manifest):
    best = None
    for page in range(1, 11):
        with get(
            f"https://api.github.com/repos/{REPO}/releases?per_page=100&page={page}"
        ) as response:
            releases = json.load(response)
        for release in releases:
            if release["draft"]:
                continue
            version = match_release(release["tag_name"], release["prerelease"], current)
            if version and (not best or version_key(version) > version_key(best[0])):
                if any(asset["name"] == manifest for asset in release["assets"]):
                    best = version, release.get("body") or ""
        if len(releases) < 100:
            break
    return best


def check():
    if install.recover() or host.state() != win32service.SERVICE_RUNNING:
        return 0
    build = read(host.BUNDLE / "build.json")
    opts = read(SETTINGS)
    CACHE.mkdir(exist_ok=True)
    last = read(STATE)
    request = opts.get("request", "")
    manual = request and request != last.get("request")
    waiting = last.get("status") == "waiting"
    if (
        not manual
        and not waiting
        and STATE.exists()
        and STATE.stat().st_mtime > time.time() - 43200
    ):
        return 0
    checked = datetime.now(UTC).isoformat()

    def save(status, **extra):
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                dict(status=status, request=request, checkedAt=checked, **extra)
            ),
            encoding="utf-8",
        )
        tmp.replace(STATE)

    try:
        arch = build["arch"]
        name = f"windows-{arch}.json"
        best = newest(build["version"], name)
        if not best:
            save("unpublished")
            return 0
        version, notes = best
        if version == build["version"]:
            save("current")
            return 0

        def fetch(asset, source=None):
            tag = "server/v" + (source or version)
            if not match_release(tag, "-" in version, build["version"]):
                raise ValueError("Invalid block source")
            return get(
                f"https://github.com/{REPO}/releases/download/{quote(tag, safe='')}/{asset}"
            )

        with fetch(name) as manifest, fetch(name + ".sig") as signature:
            info = verify(
                (host.BUNDLE / "updates.pem").read_bytes(),
                manifest.read(),
                signature.read(),
                version,
                arch,
            )
        if not is_upgrade(build, info):
            save("ahead" if info["sequence"] < build.get("sequence", 0) else "current")
            return 0
        exe = CACHE / info["file"]
        plan = (
            None if valid(exe, info) else InstallerParts(CACHE / "base.bin", info, arch)
        )
        details = dict(
            available=version, notes=notes, size=plan.transfer_size if plan else 0
        )
        if not opts.get("automatic", True) and not (
            (manual or waiting) and opts.get("install")
        ):
            save("available", **details)
            return 0
        if plan:
            save("downloading", **details)
            plan.assemble(exe, fetch)
        if not valid(exe, info):
            raise ValueError("Invalid update hash")
        if requires_authenticode(build, info):
            subprocess.run(
                [
                    host.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe",
                    "-NoProfile",
                    "-Command",
                    "if ((Get-AuthenticodeSignature -LiteralPath $env:FERELIX_INSTALLER).Status -ne 'Valid') {exit 1}",
                ],
                env={**os.environ, "FERELIX_INSTALLER": str(exe)},
                check=True,
            )
        if host.request() != "0":
            save("waiting", **details)
            return 0
        if (
            read(SETTINGS) != opts
            or host.state() != win32service.SERVICE_RUNNING
            or host.read("Active") != str(host.CURRENT)
        ):
            return 0
        save("installing", **details)
        code = subprocess.call(
            [exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/AUTOMATIC"]
        )
        if code:
            save("waiting" if code == 2 else "error", **details)
            return 1
        save("current")
        exe.unlink()
        return 0
    except Exception:
        save("error")
        raise
