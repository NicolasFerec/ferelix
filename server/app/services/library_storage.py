"""Bound the lifetime of stale provider data and previously catalogued images."""

import asyncio
import logging
import os
import re
from datetime import UTC, timedelta
from itertools import batched
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlalchemy import delete, func, insert, select, update

from app.database import async_session_maker
from app.models import Artwork, Library, MediaFile, MetadataCache, MetadataJob
from app.models.metadata import ManagedImage
from app.services.image_cache import image_lock
from app.services.metadata.files import metadata_directory
from app.services.metadata.http import utcnow
from app.services.scan_workers import video_budget
from app.services.thumbnails import DEFAULT_THUMBNAIL_DIR

logger = logging.getLogger(__name__)
_THUMBNAIL = re.compile(r"(?:v2-)?[0-9a-f]{64}\.webp")
_CARD = re.compile(r"[0-9a-f]{64}\.w300\.webp")
_HASH = re.compile(r"[0-9a-f]{64}\.webp")


class ImageUsage(BaseModel):
    artwork_bytes: int
    thumbnail_bytes: int


def _roots() -> tuple[Path, Path]:
    return metadata_directory().absolute() / "artwork", Path(
        os.getenv("FERELIX_THUMBNAIL_DIR", DEFAULT_THUMBNAIL_DIR)
    ).absolute()


def _size(directory: Path, *, sharded: bool = False) -> int:
    if directory.is_symlink() or not directory.is_dir():
        return 0
    size = 0
    with os.scandir(directory) as entries:
        for entry in entries:
            try:
                if sharded and re.fullmatch(r"[0-9a-f]{2}", entry.name) and entry.is_dir(follow_symlinks=False):
                    size += _size(Path(entry.path))
                elif (
                    not sharded
                    and (_THUMBNAIL.fullmatch(entry.name) or _CARD.fullmatch(entry.name))
                    and entry.is_file(follow_symlinks=False)
                ):
                    size += entry.stat(follow_symlinks=False).st_size
            except FileNotFoundError:
                continue
    return size


def image_usage() -> ImageUsage:
    artwork, thumbs = _roots()
    return ImageUsage(artwork_bytes=_size(artwork, sharded=True), thumbnail_bytes=_size(thumbs))


def _discard(path: Path, libraries: list[Path], cutoff: float) -> bool:
    art, thumbs = _roots()
    if not (
        (path.parent == thumbs and _THUMBNAIL.fullmatch(path.name))
        or (path.parent == art / path.name[:2] and _HASH.fullmatch(path.name))
    ):
        return False
    if path.resolve() != path or any(path.is_relative_to(root) for root in libraries):
        return False
    try:
        with image_lock:
            if path.stat().st_mtime >= cutoff or not path.is_file() or path.is_symlink():
                return False
            if path.parent == art / path.name[:2]:
                card = path.with_suffix(".w300.webp")
                if not card.is_symlink() and card.is_file():
                    card.unlink()
            path.unlink()
    except FileNotFoundError:
        pass
    return True


async def maintain_storage(grace_period_days: int, session_factory: Any = async_session_maker) -> None:
    now = utcnow()
    cutoff = now - timedelta(days=max(7, grace_period_days))
    async with session_factory() as session:
        await session.execute(delete(MetadataCache).where(MetadataCache.expires_at < now))
        latest = select(func.max(MetadataJob.id)).group_by(MetadataJob.item_id)
        await session.execute(
            delete(MetadataJob).where(
                MetadataJob.status.in_(("done", "cancelled", "failed", "needs_identification")),
                MetadataJob.updated_at < cutoff,
                MetadataJob.id.not_in(latest),
            )
        )
        await session.commit()
        art, _ = _roots()
        cwd = await asyncio.to_thread(Path.cwd)
        live = {str(art.parent / name) for name in await session.scalars(select(Artwork.path))}
        live.update(
            str(cwd / name)
            for name in await session.scalars(
                select(MediaFile.thumbnail_path).where(MediaFile.thumbnail_path.is_not(None))
            )
            if name
        )
        cached = await session.scalars(
            select(MetadataCache.payload["path"].as_string()).where(MetadataCache.provider == "artwork")
        )
        live.update(str(art.parent / path) for path in cached if path)
        known = dict((await session.execute(select(ManagedImage.path, ManagedImage.unused_since))).tuples().all())
        libraries = [cwd / p for library in await session.scalars(select(Library)) for p in library.paths]
        await session.commit()
        for page in batched(live - known.keys(), 500):
            if video_budget.playing:
                return
            await session.execute(insert(ManagedImage), [{"path": p} for p in page])
            await session.commit()
        mark = [path for path, since in known.items() if since is None and path not in live]
        restore = [path for path, since in known.items() if since and path in live]
        for paths, stamp in ((mark, now), (restore, None)):
            for page in batched(paths, 500):
                if video_budget.playing:
                    return
                await session.execute(
                    update(ManagedImage).where(ManagedImage.path.in_(page)).values(unused_since=stamp)
                )
                await session.commit()
        candidates = [path for path, since in known.items() if path not in live and since and since < cutoff]
        for page in batched(candidates, 100):
            if video_budget.playing:
                return
            removed = await asyncio.to_thread(_sweep, page, libraries, cutoff.replace(tzinfo=UTC).timestamp())
            if removed:
                await session.execute(delete(ManagedImage).where(ManagedImage.path.in_(removed)))
                await session.commit()


def _sweep(page: tuple[str, ...], libraries: list[Path], cutoff: float) -> list[str]:
    libraries = [library.resolve() for library in libraries]
    removed = []
    for path in page:
        try:
            if _discard(Path(path), libraries, cutoff):
                removed.append(path)
        except OSError:
            logger.warning("Cannot remove unused image %s", path, exc_info=True)
    return removed
