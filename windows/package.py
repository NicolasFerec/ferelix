"""Assemble the relocatable server on a build machine, never on a user's PC."""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = HERE / "cache"
DIST = HERE / "dist"


def extract(name: str, url: str, digest: str):
    target = CACHE / (name + ".zip")
    if not target.exists():
        urllib.request.urlretrieve(url, target)
    if hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Incorrect checksum for {name}")
    with zipfile.ZipFile(target) as archive:
        archive.extractall(DIST / name)


def assemble(version: str):
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-(?:alpha|beta|rc|rolling)\.[1-9]\d*)?", version):
        raise ValueError("Invalid version")
    CACHE.mkdir(exist_ok=True)
    for group in ("ffmpeg", "python", "dotnet", "app"):
        (CACHE / f"{group}.marker").write_bytes(f"Ferelix-block-v1:{group}:15882c610dab".encode("ascii"))
    if DIST.exists():
        shutil.rmtree(DIST)
    extract("python", "https://www.python.org/ftp/python/3.15.3/python-3.15.3-embed-amd64.zip",
            "7a81e95e5d28752c0a22b3eb6511738ce22749c78d58785bcd41678477b1be50")
    extract("ffmpeg", "https://github.com/jellyfin/jellyfin-ffmpeg/releases/download/v7.1.4-3/jellyfin-ffmpeg_7.1.4-3_portable_win64-clang-gpl.zip",
            "113adeb702683c38be40a65d859f8ef7ffb07bae9df16dfb6c3df5ac3d95ef3c")
    requirements = CACHE / "requirements.txt"
    subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-emit-project", "--output-file",
                    str(requirements), "--quiet"], cwd=ROOT / "server", check=True)
    subprocess.run(["uv", "pip", "install", "--no-build", "--require-hashes", "--python-platform", "windows",
                    "--python-version", "3.15.3", "--target", str(DIST / "python/packages"),
                    "-r", str(requirements)], check=True)
    (DIST / "python/python315._pth").write_text("python315.zip\n.\npackages\npackages/win32\npackages/win32/lib\n../server\n", encoding="ascii")
    for folder in ("app", "alembic"):
        shutil.copytree(ROOT / "server" / folder, DIST / "server" / folder,
                        ignore=shutil.ignore_patterns("__pycache__", "static", "*.pyc", ".env*"))
    shutil.copy2(ROOT / "server/alembic.ini", DIST / "server")
    shutil.copytree(ROOT / "clients/web/dist", DIST / "server/app/static")
    for source, name in (("server", "AGPL-3.0"), ("clients/web", "GPL-3.0")):
        shutil.copy2(ROOT / source / "LICENSE", DIST / f"server/app/static/{name}.txt")
    shutil.copy2(ROOT / "clients/web/LICENSE", DIST / "ffmpeg/LICENSE.txt")
    shutil.copy2(HERE / "launch.py", DIST / "server")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    sequence = int(subprocess.check_output(["git", "rev-list", "--first-parent", "--count", "HEAD"], cwd=ROOT))
    if "-rolling." in version and version != f"0.0.0-rolling.{sequence}":
        raise ValueError("Unexpected rolling version")
    (DIST / "build.json").write_text(json.dumps(dict(version=version, revision=revision, sequence=sequence)), encoding="utf-8")


if __name__ == "__main__":
    assemble(sys.argv[1])
