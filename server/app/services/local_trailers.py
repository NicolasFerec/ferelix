"""Classify extras before discovery, independently of traversal and probe order."""

import re
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MediaFile, MediaItem
from app.services.catalogue import available_file_filter

_SUFFIX = re.compile(r"(?:^|[-._ ])trailer$", re.IGNORECASE)


def trailer_targets(paths: list[Path], root: Path, series: bool) -> dict[Path, str]:
    """NULL means primary media, empty string means an unassociated extra."""
    movies: dict[Path, list[Path]] = defaultdict(list)
    named: dict[tuple[Path, str], list[Path]] = defaultdict(list)
    extras: dict[Path, tuple[Path, str]] = {}
    for path in paths:
        if path.parent != root and path.parent.name.casefold() == "trailers":
            extras[path] = path.parent.parent, path.stem
        elif match := _SUFFIX.search(path.stem):
            extras[path] = path.parent, path.stem[: match.start()].strip()
        elif not series:
            movies[path.parent].append(path)
            named[path.parent, path.stem.casefold()].append(path)

    targets = {}
    for path, (directory, name) in extras.items():
        targets[path] = ""
        if series:
            parts = directory.relative_to(root).parts
            if parts:
                targets[path] = str(root / parts[0])
            continue
        candidates = movies[directory]
        if len(candidates) == 1 and directory != root:
            targets[path] = str(candidates[0])
        elif name:
            matches = named[directory, name.casefold()]
            if len(matches) == 1:
                targets[path] = str(matches[0])
    return targets


async def local_trailer_ids(session: AsyncSession, item: MediaItem, file_ids: list[int]) -> list[int]:
    if item.kind == "series":
        directory = (item.provider_data or {}).get("directory")
        if not directory:
            return []
        target = MediaFile.trailer_for == directory
    elif item.kind == "movie" and file_ids:
        target = MediaFile.trailer_for.in_(select(MediaFile.file_path).where(MediaFile.id.in_(file_ids)))
    else:
        return []
    return list(
        await session.scalars(
            select(MediaFile.id)
            .where(target, MediaFile.scan_error.is_(None), available_file_filter())
            .order_by(MediaFile.file_path)
        )
    )
