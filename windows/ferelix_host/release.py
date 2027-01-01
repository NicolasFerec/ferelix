"""Release selection, signed manifests and exact installer reconstruction."""

import hashlib
import json
import mmap
import re
from contextlib import closing
from urllib.error import HTTPError

# The third delimiter is part of the v1 wire format, including on old clients.
GROUPS = ("ffmpeg", "python", "dotnet", "app")
MARKERS = tuple(f"Ferelix-block-v1:{name}:15882c610dab".encode() for name in GROUPS)
VERSION = re.compile(
    r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-(alpha|beta|rc)\.([1-9][0-9]*))?"
)


def version_key(version):
    if not (match := VERSION.fullmatch(version)):
        raise ValueError("Invalid version")
    major, minor, patch, phase, number = match.groups()
    return (
        int(major),
        int(minor),
        int(patch),
        ("alpha", "beta", "rc", None).index(phase),
        int(number or 0),
    )


def follows_preview(build):
    return "-" in build["version"] or build.get("preview") is True


def match_release(tag, preview, allow_preview):
    if not tag.startswith("server/v"):
        return None
    version = tag[8:]
    if (
        not VERSION.fullmatch(version)
        or ("-" in version) != preview
        or (preview and not allow_preview)
    ):
        return None
    return version


def is_upgrade(build, info):
    return (
        (follows_preview(build) or "-" not in info["version"])
        and info["sequence"] >= build.get("sequence", 0)
        and version_key(info["version"]) > version_key(build["version"])
    )


def verify(pem, manifest, signature, version, arch):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size < 3072:
        raise ValueError("Invalid update key")
    key.verify(signature, manifest, padding.PKCS1v15(), hashes.SHA256())
    info = json.loads(manifest)
    if (
        info["version"] != version
        or info["file"] != f"Ferelix-Server-{version}-win-{arch}.exe"
    ):
        raise ValueError("Release mismatch")
    return info


def requires_authenticode(build, info):
    return (
        build.get("authenticode") is not False or info.get("authenticode") is not False
    )


def offsets(data):
    start = 0
    for marker in MARKERS:
        yield start
        start = data.find(marker, start + 1)
        if start < 0:
            raise ValueError("Missing installer marker")
    yield start
    yield len(data)


def valid(path, info):
    if not path.is_file() or path.stat().st_size != info["size"]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == info["sha256"]


def copy_block(stream, target, info, *, local=False):
    remaining = info["size"]
    digest = hashlib.sha256()
    while remaining:
        data = stream.read(min(remaining, 128 * 1024))
        if not data:
            raise ValueError("Truncated block")
        digest.update(data)
        target.write(data)
        remaining -= len(data)
    if digest.hexdigest() != info["sha256"] or (not local and stream.read(1)):
        raise ValueError("Invalid installer block")


class InstallerParts:
    def __init__(self, cache, info, arch):
        self.cache, self.info, self.arch = cache, info, arch
        self.local = {}
        if "parts" not in info or not cache.is_file():
            return
        parts = info["parts"]
        if (
            len(parts) != len(MARKERS) + 1
            or any(p["size"] <= 0 for p in parts)
            or sum(p["size"] for p in parts) != info["size"]
        ):
            raise ValueError("Invalid installer recipe")
        try:
            with (
                cache.open("rb") as stream,
                mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data,
            ):
                bounds = list(offsets(data))
                for i, part in enumerate(parts):
                    start, end = bounds[i : i + 2]
                    if (
                        end - start == part["size"]
                        and hashlib.sha256(memoryview(data)[start:end]).hexdigest()
                        == part["sha256"]
                    ):
                        self.local[i] = start
        except (OSError, ValueError):
            self.local.clear()

    @property
    def transfer_size(self):
        if not self.local:
            return self.info["size"]
        return sum(
            p["size"] for i, p in enumerate(self.info["parts"]) if i not in self.local
        )

    def assemble(self, target, fetch):
        with target.open("wb") as output:
            if self.local:
                try:
                    for i, part in enumerate(self.info["parts"]):
                        if i in self.local:
                            with self.cache.open("rb") as source:
                                source.seek(self.local[i])
                                copy_block(source, output, part, local=True)
                        else:
                            with closing(
                                fetch(
                                    f"windows-{self.arch}-{i}.bin", part.get("source")
                                )
                            ) as source:
                                copy_block(source, output, part)
                    return
                except HTTPError as exc:
                    if not part.get("source") or exc.code not in (404, 410):
                        raise
                    exc.close()
                    output.seek(0)
                    output.truncate()
            with closing(fetch(self.info["file"], None)) as source:
                copy_block(source, output, self.info)
