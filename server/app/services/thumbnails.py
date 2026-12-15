"""Thumbnail extraction helpers for scanned media files."""

import asyncio
import hashlib
import logging
import os
import subprocess
import tempfile
from datetime import timedelta
from itertools import batched
from pathlib import Path

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database import async_session_maker
from app.models import Artwork, MediaFile, MediaItem, MediaItemFile, MetadataJob
from app.models.metadata import EpisodeArtworkJob
from app.services import activity
from app.services.catalogue import visible_media_filter
from app.services.image_cache import reuse_image
from app.services.metadata.files import artwork_path
from app.services.metadata.http import utcnow
from app.services.scan_workers import BACKGROUND_PREFIX, video_budget

logger = logging.getLogger(__name__)

DEFAULT_THUMBNAIL_DIR = "/tmp/ferelix-thumbnails"


def thumbnail_cache_dir() -> Path:
    """Return the directory used for generated screenshot thumbnails."""
    path = Path(os.getenv("FERELIX_THUMBNAIL_DIR", DEFAULT_THUMBNAIL_DIR))
    path.mkdir(parents=True, exist_ok=True, mode=0o755)
    return path


def thumbnail_path_for_media(file_path: str | Path) -> Path:
    """Return the deterministic thumbnail path for a media file path."""
    path = Path(file_path)
    try:
        info = path.stat()
        key = f"{path}:{info.st_size}:{info.st_mtime_ns}"
    except OSError:
        key = str(path)
    digest = hashlib.sha256(key.encode()).hexdigest()
    return thumbnail_cache_dir() / f"{digest}.webp"


def screenshot_timestamp(duration: float | None) -> float:
    """Choose a representative timestamp away from credits and black leaders."""
    if not duration or duration <= 0:
        return 10.0

    if duration < 30:
        return 0.0 if duration < 1 else duration * 0.35

    return min(max(duration * 0.2, 30.0), duration * 0.8)


def generate_video_thumbnail(
    file_path: str | Path,
    duration: float | None = None,
    *,
    force: bool = False,
) -> str | None:
    """Extract a scaled WebP screenshot for a media file.

    Returns the generated thumbnail path, or ``None`` when ffmpeg cannot create
    one. Failures should not block library scans.
    """
    source_path = Path(file_path)
    if not source_path.exists():
        return None

    output_path = thumbnail_path_for_media(source_path)
    if not force and reuse_image(output_path):
        return str(output_path)

    descriptor, temporary_name = tempfile.mkstemp(suffix=".webp", dir=output_path.parent)
    os.close(descriptor)
    temporary_path = Path(temporary_name)

    timestamp = screenshot_timestamp(duration)
    command = [
        *BACKGROUND_PREFIX,
        os.getenv("FERELIX_FFMPEG_PATH", "ffmpeg"),
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-threads",
        "1",
        "-filter_threads",
        "1",
        "-ss",
        f"{timestamp:.3f}",
        "-i",
        str(source_path),
        "-map",
        "0:V:0",
        "-an",
        "-sn",
        "-frames:v",
        "1",
        "-vf",
        "scale=480:270:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=480:270:(ow-iw)/2:(oh-ih)/2,setsar=1",
        "-pix_fmt",
        "yuv420p",
        "-c:v",
        "libwebp",
        "-quality",
        "75",
        "-compression_level",
        "3",
        str(temporary_path),
    ]

    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=45, check=False)
        if result.returncode != 0 or temporary_path.stat().st_size == 0:
            logger.warning("ffmpeg thumbnail extraction failed for %s: %s", source_path, result.stderr)
            return None
        temporary_path.chmod(0o644)
        temporary_path.replace(output_path)
        return str(output_path)
    except subprocess.TimeoutExpired:
        logger.warning("Thumbnail extraction timed out for %s", source_path)
        return None
    except Exception as exc:
        logger.warning("Thumbnail extraction failed for %s: %s", source_path, exc, exc_info=True)
        return None

    finally:
        temporary_path.unlink(missing_ok=True)


# Coalesce across HTTP requests and the background consumer, including concurrent editions.
_inflight: dict[int, asyncio.Task[Path | None]] = {}


def _image_filter():
    return or_(Artwork.role == "poster", and_(MediaItem.kind == "episode", Artwork.role.in_(("backdrop", "still"))))


def _uncovered(media_id, *, ready=False):
    # A single physical file can supply several independently illustrated episodes.
    query = (
        select(MediaItemFile.item_id)
        .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
        .correlate(MediaFile)
        .where(
            MediaItemFile.media_file_id == media_id,
            ~select(Artwork.id).where(Artwork.item_id == MediaItem.id, _image_filter()).exists(),
        )
    )
    if ready:
        query = query.where(
            ~select(EpisodeArtworkJob.item_id).where(EpisodeArtworkJob.item_id == MediaItem.id).exists(),
            ~select(MetadataJob.id)
            .where(
                MetadataJob.item_id.in_([MediaItem.id, MediaItem.series_id, MediaItem.parent_id]),
                MetadataJob.mode != "export",
                MetadataJob.status.in_(("pending", "running")),
            )
            .exists(),
        )
    return query.exists()


def _eligible():
    return and_(
        visible_media_filter(),
        MediaFile.scan_error.is_(None),
        _uncovered(MediaFile.id, ready=True),
        or_(MediaFile.thumbnail_retry_at.is_(None), MediaFile.thumbnail_retry_at <= utcnow()),
    )


async def _capture(file: MediaFile) -> str | None:
    try:
        return await video_budget.run(generate_video_thumbnail, file.file_path, file.duration)
    except OSError:
        logger.exception("Thumbnail cache unavailable")
        return None


async def thumbnail_for_file(session: AsyncSession, media_id: int) -> Path | None:
    file = await session.scalar(select(MediaFile).where(MediaFile.id == media_id, visible_media_filter()))
    if file is None:
        return None
    art = await session.scalar(
        select(Artwork)
        .join(MediaItem, MediaItem.id == Artwork.item_id)
        .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
        .where(MediaItemFile.media_file_id == media_id, _image_filter(), ~_uncovered(media_id))
        .order_by(MediaItemFile.position, (Artwork.role == "backdrop").desc())
        .limit(1)
    )
    if art:
        image = artwork_path(art.path)
        if await asyncio.to_thread(image.is_file):
            return image
    if file.thumbnail_path and await asyncio.to_thread(Path(file.thumbnail_path).is_file):
        return Path(file.thumbnail_path)
    await session.commit()
    task = _inflight.get(media_id)
    if task is None:
        if len(_inflight) >= 64:
            return None
        factory = async_sessionmaker(session.bind, expire_on_commit=False)
        task = asyncio.create_task(_capture_and_save(factory, media_id))
        _inflight[media_id] = task
        task.add_done_callback(lambda _: _inflight.pop(media_id, None))
    return await asyncio.shield(task)


async def _capture_and_save(factory: async_sessionmaker[AsyncSession], media_id: int) -> Path | None:
    async with factory() as session:
        file = await session.scalar(select(MediaFile).where(MediaFile.id == media_id, _eligible()))
        if file is None:
            return None
        await session.commit()
        with activity.track("thumbnail", file_id=media_id):
            generated = await _capture(file)
            # A rescan may have replaced the file during extraction.
            saved = await session.scalar(
                update(MediaFile)
                .where(
                    MediaFile.id == media_id,
                    MediaFile.file_path == file.file_path,
                    MediaFile.file_size == file.file_size,
                    MediaFile.file_modified_at == file.file_modified_at,
                    _eligible(),
                )
                .values(
                    thumbnail_path=generated, thumbnail_retry_at=None if generated else utcnow() + timedelta(hours=6)
                )
                .returning(MediaFile.id)
                .execution_options(synchronize_session=False)
            )
            await session.commit()
            return Path(generated) if saved and generated else None


_cursor = 0


async def fill_thumbnails() -> int:
    # Keyset pagination prevents rescanning the entire covered prefix on each capture.
    global _cursor
    async with async_session_maker() as session:
        ids = list(
            await session.scalars(
                select(MediaFile.id)
                .where(MediaFile.id > _cursor, MediaFile.thumbnail_path.is_(None), _eligible())
                .order_by(MediaFile.id)
                .limit(64)
            )
        )

    async def fill(media_id: int) -> None:
        async with async_session_maker() as session:
            await thumbnail_for_file(session, media_id)

    for batch in batched(ids, video_budget.limit):
        await asyncio.gather(*(fill(i) for i in batch))
    _cursor = ids[-1] if ids else 0
    return len(ids)
