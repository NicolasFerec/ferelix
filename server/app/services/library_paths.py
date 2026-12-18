"""Directory membership shared by the scanner, discovery, catalogue and playback."""

import os
from pathlib import Path

from sqlalchemy import ColumnElement, func, or_, select, union_all

from app.models import Library, MediaFile
from app.models.library import LibraryFolder


def library_roots():
    return union_all(
        select(Library.id.label("id"), Library.path, Library.enabled),
        select(LibraryFolder.library_id, LibraryFolder.path, Library.enabled)
        .select_from(LibraryFolder)
        .join(Library, Library.id == LibraryFolder.library_id),
    ).subquery()


def library_file_filter(library_path: str | list[str]) -> ColumnElement[bool]:
    paths = [library_path] if isinstance(library_path, str) else library_path
    prefixes = [path.rstrip(os.sep) + os.sep for path in paths]
    return or_(*(func.substr(MediaFile.file_path, 1, len(prefix)) == prefix for prefix in prefixes))


def paths_conflict(paths: list[str], existing: list[str]) -> bool:
    occupied = {Path(p).resolve() for p in existing}
    return any(Path(p).resolve() in occupied for p in paths)


def normalized_paths(paths: list[str]) -> list[str]:
    result = []
    resolved: list[Path] = []
    for value in paths:
        path = Path(value.strip())
        if not value.strip() or ".." in path.parts or (os.name == "nt" and not path.is_absolute()):
            raise ValueError("Invalid library path")
        root = path.resolve()
        if any(root.is_relative_to(other) or other.is_relative_to(root) for other in resolved):
            raise ValueError("Library folders must be distinct and cannot contain one another")
        resolved.append(root)
        result.append(str(path))
    if not result:
        raise ValueError("A library folder is required")
    return result
