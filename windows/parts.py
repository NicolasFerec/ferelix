"""Split the final (already signed) installer without modifying a single byte."""
import hashlib
import json
import sys
from pathlib import Path


def split(installer: Path):
    arch = installer.stem.rsplit("-win-", 1)[-1]
    if arch not in {"x64", "arm64"}:
        raise ValueError("Unexpected installer architecture")
    data = installer.read_bytes()
    offsets = [0]
    for group in ("ffmpeg", "python", "dotnet", "app"):
        marker = f"Ferelix-block-v1:{group}:15882c610dab".encode("ascii")
        offsets.append(data.index(marker, offsets[-1] + 1))
    offsets.append(len(data))
    for index, (start, end) in enumerate(zip(offsets, offsets[1:])):
        block = memoryview(data)[start:end]
        (installer.parent / f"windows-{arch}-{index}.bin").write_bytes(block)
        yield {"size": len(block), "sha256": hashlib.sha256(block).hexdigest()}


if __name__ == "__main__":
    print(json.dumps(list(split(Path(sys.argv[1])))))
