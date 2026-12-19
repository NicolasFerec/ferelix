"""Split the signed installer, reusing byte-identical assets from the same channel."""
import hashlib
import json
import re
import sys
from pathlib import Path


def published_parts(releases, version, arch):
    preview = "-" in version
    assets = {}
    for release in releases:
        tag = release["tag_name"]
        if release["draft"] or release["prerelease"] != preview:
            continue
        if not re.fullmatch(r"server/v[0-9]+\.[0-9]+\.[0-9]+(?:-(?:alpha|beta|rc)\.[1-9][0-9]*)?", tag):
            continue
        if ("-" in tag) != preview or tag == f"server/v{version}":
            continue
        for asset in release["assets"]:
            if asset["state"] == "uploaded" and re.fullmatch(rf"windows-{arch}-[123]\.bin", asset["name"]):
                # GitHub lists recent releases first. Only reference physical assets,
                # never another manifest, so lookup always takes one hop.
                assets.setdefault((asset["name"], asset["size"], asset.get("digest")), tag[8:])
    return assets


def split(installer: Path, releases=()):
    arch = installer.stem.rsplit("-win-", 1)[-1]
    if arch not in {"x64", "arm64"}:
        raise ValueError("Unexpected installer architecture")
    version = installer.stem.removeprefix("Ferelix-Server-").removesuffix(f"-win-{arch}")
    assets = published_parts(releases, version, arch)
    data = installer.read_bytes()
    offsets = [0]
    for group in ("ffmpeg", "python", "dotnet", "app"):
        marker = f"Ferelix-block-v1:{group}:15882c610dab".encode("ascii")
        offsets.append(data.index(marker, offsets[-1] + 1))
    offsets.append(len(data))
    for index, (start, end) in enumerate(zip(offsets, offsets[1:])):
        block = memoryview(data)[start:end]
        path = installer.parent / f"windows-{arch}-{index}.bin"
        digest = hashlib.sha256(block).hexdigest()
        part = {"size": len(block), "sha256": digest}
        source = assets.get((path.name, len(block), f"sha256:{digest}"))
        if source:
            part["source"] = source
            path.unlink(missing_ok=True)
            print(f"Reusing {path.name} from server/v{source} ({len(block)} bytes)", file=sys.stderr)
        else:
            path.write_bytes(block)
        yield part


if __name__ == "__main__":
    history = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8-sig")) if len(sys.argv) > 2 else []
    print(json.dumps(list(split(Path(sys.argv[1]), history))))
