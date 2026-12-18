"""Plan and publish a single rolling snapshot of the native server packages."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

TAG = "server/rolling"
INSTALLER = "Ferelix-Server-rolling-win-x64.exe"
MANIFEST = "windows-x64.json"


def command(*args):
    return subprocess.check_output(args, text=True).strip()


def current():
    # Ignore stale retries and builds that completed after a newer relevant push.
    latest = command(
        "gh",
        "api",
        "repos/{owner}/{repo}/actions/workflows/server-rolling.yml/runs?event=push&branch=main&per_page=1",
        "--jq",
        ".workflow_runs[0].id",
    )
    if latest != os.environ["GITHUB_RUN_ID"]:
        print("Superseded by another server rolling run")
        return False
    return True


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(directory, version, revision):
    manifest = json.loads((directory / MANIFEST).read_bytes())
    if (manifest["version"], manifest["revision"], manifest["file"]) != (version, revision, INSTALLER):
        raise ValueError("Unexpected Windows build")
    files = [INSTALLER, INSTALLER + ".sha256"]
    if digest(directory / INSTALLER) != manifest["sha256"] or len(manifest["parts"]) != 5:
        raise ValueError("Incomplete Windows installer")
    for index, part in enumerate(manifest["parts"]):
        name = f"windows-x64-{index}.bin"
        if digest(directory / name) != part["sha256"]:
            raise ValueError(f"Invalid installer part {index}")
        files.append(name)

    # Keep fixed download URLs without accumulating packages on the rolling release.
    prefix = f"ferelix-server-{version}"
    sums = (directory / f"{prefix}-linux.sha256").read_text().splitlines()
    rolling_sums = []
    for ext in ("deb", "rpm"):
        source = directory / f"{prefix}-x86_64.{ext}"
        checksum = digest(source)
        if f"{checksum}  {source.name}" not in sums:
            raise ValueError(f"Invalid {ext} checksum")
        name = f"ferelix-server-rolling-x86_64.{ext}"
        source.rename(directory / name)
        files.append(name)
        rolling_sums.append(f"{checksum}  {name}\n")
    files.append("ferelix-server-rolling-linux.sha256")
    (directory / files[-1]).write_text("".join(rolling_sums))
    files.extend([MANIFEST + ".sig", MANIFEST])
    paths = [str(directory / name) for name in files]
    if not all(Path(path).stat().st_size for path in paths):
        raise ValueError("Empty asset")
    return paths


def refresh(tag, files, notes):
    # Finish the payload before advertising the new signed update to Windows.
    command("gh", "release", "upload", tag, "--clobber", *files[:-2])
    command("gh", "release", "upload", tag, "--clobber", *files[-2:])
    command("gh", "release", "edit", tag, "--notes", notes, "--prerelease", "--latest=false")


def publish(files, version, revision):
    tags = command(
        "gh",
        "api",
        "--paginate",
        "repos/{owner}/{repo}/releases?per_page=100",
        "--jq",
        ".[].tag_name",
    ).splitlines()
    if not current():
        return
    notes = f"Windows x64 and Linux x86_64 · {version} · {revision}"
    if TAG not in tags:
        command(
            "gh",
            "release",
            "create",
            TAG,
            "--target",
            revision,
            "--prerelease",
            "--latest=false",
            "--title",
            "Ferelix Server · Rolling",
            "--notes",
            notes,
            *files,
        )
    else:
        refresh(TAG, files, notes)

    # Old updaters only know this URL. Mirror Windows assets where the
    # legacy feed exists, without creating it on new installations.
    if "windows/rolling" in tags:
        windows = [path for path in files if Path(path).name.startswith(("Ferelix-Server-", "windows-x64"))]
        refresh("windows/rolling", windows, f"Windows x64 · {version} · {revision}")


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        if current():
            sequence = command("git", "rev-list", "--first-parent", "--count", "HEAD")
            with open(os.environ["GITHUB_OUTPUT"], "a") as out:
                print(f"version=0.0.0-rolling.{sequence}", file=out)
    elif sys.argv[1] == "publish":
        version, revision = os.environ["VERSION"], os.environ["GITHUB_SHA"]
        publish(prepare(Path("dist"), version, revision), version, revision)
    else:
        raise ValueError("Expected plan or publish")
