"""Coalesce filesystem notifications and submit only stable paths to the scanner."""

import asyncio
import logging
import os
import stat
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from itertools import batched
from pathlib import Path

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from watchfiles import Change, watch

from app.database import async_session_maker
from app.models import Library, MediaFile, Settings
from app.services import activity, scanner
from app.services.local_trailers import trailer_targets
from app.services.scan_workers import video_budget

logger = logging.getLogger(__name__)
_SETTLE_SECONDS = 3
_reload: asyncio.Event | None = None


def libraries_changed() -> None:
    if _reload is not None:
        _reload.set()


def _expand(root: Path, changes: set[tuple[Change, str]]) -> set[Path]:
    paths = set()
    absolute = root.absolute()
    expanded = set()
    for change, name in sorted(changes, key=lambda event: len(event[1])):
        path = Path(name)
        if path == absolute or not path.is_relative_to(absolute) or ".." in path.parts:
            continue
        path = root / path.relative_to(absolute)
        if change == Change.added and any(parent in expanded for parent in path.parents):
            continue
        if change == Change.added and path.is_dir() and not path.is_symlink():
            try:
                entries = scanner._collect_video_files(path, None)
            except OSError:
                logger.warning("Cannot read new folder %s, deferring to scheduled scan", path, exc_info=True)
                continue
            expanded.add(path)
            paths.update(p for p, _, _ in entries or [])
        elif change == Change.deleted or path.suffix.lower() in scanner.VIDEO_EXTENSIONS:
            paths.add(path)
    return paths


def _snapshot(paths: set[Path]) -> dict[Path, os.stat_result | None]:
    result = {}
    for path in paths:
        try:
            info = path.stat()
        except FileNotFoundError:
            result[path] = None
        except OSError:
            logger.warning("Cannot stat %s, preserving existing record", path, exc_info=True)
        else:
            if stat.S_ISREG(info.st_mode) and path.suffix.lower() in scanner.VIDEO_EXTENSIONS:
                result[path] = info
    return result


async def _missing(session: AsyncSession, removed: set[Path]) -> list[MediaFile]:
    missing = {}
    for group in batched(removed, 100):
        # A directory move may only emit a single event for the directory itself.
        # Range comparisons use the existing path index. Use the character that immediately
        # follows the native separator in binary order, including for names with SQL wildcards.
        prefixes = [str(p) for p in group]
        query = select(MediaFile).where(
            MediaFile.deleted_at.is_(None),
            or_(
                MediaFile.file_path.in_([str(p) for p in group]),
                *(
                    and_(MediaFile.file_path >= prefix + os.sep, MediaFile.file_path < prefix + chr(ord(os.sep) + 1))
                    for prefix in prefixes
                ),
            ),
        )
        folders = tuple(prefix + os.sep for prefix in prefixes)
        for row in await session.scalars(query):
            # A locale-aware database collation can match extra paths.
            if Path(row.file_path) in removed or row.file_path.startswith(folders):
                missing[row.id] = row
    return list(missing.values())


async def _reconcile(
    session: AsyncSession, library: Library, files: dict[Path, os.stat_result | None], root: Path
) -> None:
    removed = {path for path, info in files.items() if info is None}
    present = {path: info for path, info in files.items() if info is not None}
    missing = await _missing(session, removed)
    # Never infer a move from a similar title or from the size alone.
    incoming = defaultdict(list)
    occupied = set()
    for group in batched(present if missing else (), 500):
        occupied.update(
            await session.scalars(select(MediaFile.file_path).where(MediaFile.file_path.in_([str(p) for p in group])))
        )
    for path, info in present.items():
        incoming[scanner.file_identity(info)].append(path)
    renamed: dict[str, str] = {}
    outgoing = defaultdict(list)
    for row in missing:
        outgoing[row.file_identity].append(row)
    for row in missing:
        candidates = incoming.get(row.file_identity, [])
        if row.file_identity and len(candidates) == 1 and len(outgoing[row.file_identity]) == 1:
            target = candidates[0]
            info = present[target]
            if (
                str(target) not in occupied
                and row.file_size == info.st_size
                and row.file_modified_at == scanner._file_modified_at(info)
            ):
                if row.trailer_for is None and library.library_type == "movie":
                    renamed[row.file_path] = str(target)
                row.file_path = str(target)
                row.file_name = target.name
                row.file_extension = target.suffix.lower()
                continue
        row.deleted_at = datetime.now(UTC)
    # Unchanged trailers receive no filesystem event. Move their references
    # in the same transaction as the identified movie, using the trailer index.
    for group in batched(renamed, 500):
        linked = await session.scalars(select(MediaFile).where(MediaFile.trailer_for.in_(group)))
        for trailer in linked:
            if trailer.trailer_for in renamed:
                trailer.trailer_for = renamed[trailer.trailer_for]
    await session.commit()
    if missing:
        activity.catalogue_changed()
    entries = [(p, p.name, p.suffix.lower()) for p in present]
    trailers = await asyncio.to_thread(_trailers, root, set(present), library.library_type in {"show", "tv_show"})
    stats: dict[str, int | bool] = dict.fromkeys(("new", "updated", "failed", "restored"), 0)
    await scanner.index_entries(session, entries, stats, None, trailers)


def _trailers(root: Path, paths: set[Path], series: bool) -> dict[Path, str]:
    # Only a trailer needs sibling context. Never stat every movie in a
    # flat library when a regular title is added.
    extras = trailer_targets(list(paths), root, series)
    if series or not extras:
        return extras
    directories = {
        p.parent.parent if p.parent != root and p.parent.name.lower() == "trailers" else p.parent for p in extras
    }
    for directory in directories:
        paths.update(p for p in directory.iterdir() if p.suffix.lower() in scanner.VIDEO_EXTENSIONS and p.is_file())
    return trailer_targets(list(paths), root, series)


async def _events(root: Path):
    # Recursive registration can take seconds on large mounts. Keep it off
    # the API loop and don't reserve a worker from the shared ffprobe pool.
    stop = threading.Event()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="library-watch")
    stream = watch(root, watch_filter=None, debounce=750, rust_timeout=500, yield_on_timeout=True, stop_event=stop)
    try:
        loop = asyncio.get_running_loop()
        while (changes := await loop.run_in_executor(pool, next, stream, None)) is not None:
            yield changes
    finally:
        stop.set()
        pool.submit(stream.close)
        pool.shutdown(wait=False)


def _changed_files(root: Path, changes: set[tuple[Change, str]]) -> dict[Path, os.stat_result | None] | None:
    try:
        paths = _expand(root, changes)
    except scanner._PlaybackStarted:
        return None
    return None if video_budget.playing else _snapshot(paths)


async def _stable_files(
    pending: dict[Path, tuple[os.stat_result | None, float]], due: set[Path]
) -> dict[Path, os.stat_result | None]:
    loop = asyncio.get_running_loop()
    current = await asyncio.to_thread(_snapshot, due)
    ready = {}
    for path in due:
        before, _ = pending.pop(path)
        if path not in current:
            continue
        info = current[path]
        if info is not None and (
            before is None
            or before.st_size != info.st_size
            or before.st_mtime_ns != info.st_mtime_ns
            or before.st_ino != info.st_ino
        ):
            pending[path] = (info, loop.time())
        else:
            ready[path] = info
    return ready


async def _watch(library_id: int, root: Path) -> None:
    deferred: set[tuple[Change, str]] = set()
    pending: dict[Path, tuple[os.stat_result | None, float]] = {}
    loop = asyncio.get_running_loop()
    resolved = await asyncio.to_thread(root.resolve)
    root_id = scanner.file_identity(await asyncio.to_thread(root.stat))
    next_check = loop.time() + 60
    async for changes in _events(root):
        if loop.time() >= next_check:
            if scanner.file_identity(await asyncio.to_thread(root.stat)) != root_id:
                raise FileNotFoundError(root)
            next_check = loop.time() + 60
        if any(Path(name) == root and change == Change.deleted for change, name in changes):
            raise FileNotFoundError(root)
        # Keep draining notifications during playback. Timeout ticks retry even
        # when no further events arrive after an interrupted directory walk.
        deferred.update(changes)
        if video_budget.playing:
            continue
        if deferred:
            snapshot = await asyncio.to_thread(_changed_files, root, deferred)
            if snapshot is None:
                continue
            deferred.clear()
            for path, info in snapshot.items():
                pending[path] = (info, loop.time())
        due = {p for p, (_, since) in pending.items() if loop.time() - since >= _SETTLE_SECONDS}
        if not due or video_budget.playing:
            continue
        async with scanner.scan_root(resolved), async_session_maker() as session:
            library = await session.get(Library, library_id)
            if not library or not library.enabled or not library.watch_enabled or root not in map(Path, library.paths):
                return
            await session.commit()
            if scanner.file_identity(await asyncio.to_thread(root.stat)) != root_id:
                raise FileNotFoundError(root)
            ready = await _stable_files(pending, due)
            if ready:
                await _reconcile(session, library, ready, root)


async def _supervise(library_id: int, root: Path) -> None:
    while True:
        try:
            await _watch(library_id, root)
        except Exception:
            logger.exception("Library %s watcher unavailable, retrying in 60 seconds", library_id)
        await asyncio.sleep(60)


async def monitor_libraries() -> None:
    global _reload
    reload_event = _reload = asyncio.Event()
    tasks: dict[tuple[int, Path], asyncio.Task[None]] = {}
    try:
        while True:
            reload_event.clear()
            try:
                async with async_session_maker() as session:
                    settings = await session.get(Settings, 1)
                    wanted: set[tuple[int, Path]] = set()
                    if settings is None or settings.library_watch_enabled:
                        rows = await session.scalars(select(Library).where(Library.enabled, Library.watch_enabled))
                        wanted = {(library.id, Path(path)) for library in rows for path in library.paths}
            except Exception:
                logger.exception("Could not load library watches")
                await asyncio.sleep(30)
                continue
            for key in tasks.keys() - wanted:
                task = tasks.pop(key)
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            for key in wanted - tasks.keys():
                tasks[key] = asyncio.create_task(_supervise(*key), name=f"watch-library-{key[0]}")
            await reload_event.wait()
    finally:
        _reload = None
        for task in tasks.values():
            task.cancel()
        await asyncio.gather(*tasks.values(), return_exceptions=True)
