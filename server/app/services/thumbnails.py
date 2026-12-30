"""Thumbnail extraction helpers for scanned media files."""

import asyncio
import hashlib
import io
import logging
import os
import re
import subprocess
import tempfile
from datetime import timedelta
from itertools import batched
from pathlib import Path

from PIL import Image, ImageOps
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database import async_session_maker
from app.models import Artwork, MediaFile, MediaItem, MediaItemFile, MetadataJob
from app.models.media_file import VideoTrack
from app.models.metadata import EpisodeArtworkJob
from app.services import activity, background_process
from app.services.catalogue import visible_media_filter
from app.services.image_cache import reuse_image
from app.services.metadata.files import artwork_path
from app.services.metadata.http import utcnow
from app.services.scan_workers import BACKGROUND_PREFIX, indexing, video_budget
from app.services.transcoder import get_transcoder
from app.services.transcoding.commands import HlsCommandBuilder
from app.services.transcoding.hardware import HardwareDevice, normalize_video_codec

logger = logging.getLogger(__name__)

DEFAULT_THUMBNAIL_DIR = "/tmp/ferelix-thumbnails"


def thumbnail_cache_dir() -> Path:
    """Return the directory used for generated screenshot thumbnails."""
    path = Path(os.getenv("FERELIX_THUMBNAIL_DIR", DEFAULT_THUMBNAIL_DIR))
    path.mkdir(parents=True, exist_ok=True, mode=0o755)
    return path


def thumbnail_path_for_media(file_path: str | Path, portrait: bool = False) -> Path:
    """Return the deterministic thumbnail path for a media file path."""
    path = Path(file_path)
    try:
        info = path.stat()
        key = f"{path}:{info.st_size}:{info.st_mtime_ns}"
    except OSError:
        key = str(path)
    digest = hashlib.sha256(f"{portrait}:{key}".encode()).hexdigest()
    return thumbnail_cache_dir() / f"v2-{digest}.webp"


def screenshot_timestamp(duration: float | None) -> float:
    """Choose a representative timestamp away from credits and black leaders."""
    if not duration or duration <= 0:
        return 10.0

    if duration < 30:
        return 0.0 if duration < 1 else duration * 0.35

    return min(max(duration * 0.2, 30.0), duration * 0.8)


def crop_bars(frame: Image.Image) -> Image.Image:
    """Only trim balanced dark margins. Leave dark or asymmetric scenes alone."""
    mask = frame.convert("L").point([0] * 23 + [255] * 233)
    bounds = mask.getbbox()
    if not bounds:
        return frame

    def margin(first: int, last: int, size: int) -> int:
        if abs(first - last) <= max(2, size // 50) and max(first, last) <= size // 4:
            return min(first, last) + 1 if min(first, last) else 0
        return 0

    left, top, right, bottom = bounds
    x = margin(left, frame.width - right, frame.width)
    y = margin(top, frame.height - bottom, frame.height)
    return frame.crop((x, y, frame.width - x, frame.height - y)) if x or y else frame


def encode_preview(thumbnail: Image.Image) -> bytes:
    # Preserve crisp line art and gradients. Film grain can make lossless WebP
    # disproportionately large, especially for series with no episode stills.
    lossless = io.BytesIO()
    thumbnail.save(lossless, format="WEBP", lossless=True, method=4)
    if lossless.tell() <= 96 * 1024:
        return lossless.getvalue()
    compressed = io.BytesIO()
    thumbnail.save(compressed, format="WEBP", quality=95, method=4)
    return min(lossless.getvalue(), compressed.getvalue(), key=len)


def generate_video_thumbnail(
    file_path: str | Path,
    duration: float | None = None,
    portrait: bool = False,
    device: HardwareDevice | None = None,
    depth: int = 8,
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

    output_path = thumbnail_path_for_media(source_path, portrait)
    if not force and reuse_image(output_path):
        return str(output_path)

    descriptor, temporary_name = tempfile.mkstemp(suffix=".webp", dir=output_path.parent)
    os.close(descriptor)
    temporary_path = Path(temporary_name)

    timestamp = screenshot_timestamp(duration)
    decode = HlsCommandBuilder.hardware_decode_args(device, True) if device else []
    download = "hwdownload,format=" + ("p010le" if depth > 8 else "nv12") + "," if device else ""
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
        *decode,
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
        download + "scale=w='min(min(1152,648*dar),ih*dar)':h='min(min(648,1152/dar),ih)':flags=lanczos,setsar=1",
        "-c:v",
        "png",
        "-threads:v",
        "1",
        "-f",
        "image2pipe",
        "pipe:1",
    ]

    try:
        result = background_process.run(command, capture_output=True, timeout=45, check=False)
        if result.returncode != 0 or not result.stdout:
            logger.warning("ffmpeg thumbnail extraction failed for %s: %s", source_path, result.stderr)
            return None
        with Image.open(io.BytesIO(result.stdout)) as frame:
            size = (288, 432) if portrait else (480, 270)
            thumbnail = ImageOps.fit(crop_bars(frame.convert("RGB")), size, method=Image.Resampling.LANCZOS)
            temporary_path.write_bytes(encode_preview(thumbnail))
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
        MediaFile.pending_probe.is_(None),
        MediaFile.scan_error.is_(None),
        _uncovered(MediaFile.id, ready=True),
        or_(MediaFile.thumbnail_retry_at.is_(None), MediaFile.thumbnail_retry_at <= utcnow()),
    )


async def _capture(file: MediaFile, portrait: bool, depth: int = 8) -> str | None:
    try:
        args = (file.file_path, file.duration, portrait)
        scheduler = get_transcoder().scheduler
        codec = normalize_video_codec(file.codec)
        feature = f"thumbnail:{codec}:{depth}"
        device = None
        if (
            codec
            and scheduler.hardware.devices
            and not video_budget.playing
            and video_budget.active < video_budget.limit
        ):
            await scheduler.sample(background=True)
            if not video_budget.playing and video_budget.active < video_budget.limit:
                device = scheduler.reserve_background(feature)
        if device:
            try:
                result = await video_budget.run(generate_video_thumbnail, *args, device, depth)
                if result:
                    return result
            finally:
                scheduler.release_background(device)
        result = await video_budget.run(generate_video_thumbnail, *args)
        if device and result:
            scheduler.reject_capability(device, feature)
        return result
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
    fallback = None
    if file.thumbnail_path and await asyncio.to_thread(Path(file.thumbnail_path).is_file):
        fallback = Path(file.thumbnail_path)
        if not re.fullmatch(r"[a-f0-9]{64}\.webp", fallback.name):
            return fallback
    await session.commit()
    if indexing or activity.queues["probe"].remaining:
        return fallback
    task = _inflight.get(media_id)
    if task is None:
        if len(_inflight) >= 64:
            return fallback
        factory = async_sessionmaker(session.bind, expire_on_commit=False)
        task = asyncio.create_task(_capture_and_save(factory, media_id))
        _inflight[media_id] = task
        task.add_done_callback(lambda _: _inflight.pop(media_id, None))
    return await asyncio.shield(task) or fallback


async def _capture_and_save(factory: async_sessionmaker[AsyncSession], media_id: int) -> Path | None:
    async with factory() as session:
        movie = (
            select(MediaItemFile.item_id)
            .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
            .where(MediaItemFile.media_file_id == MediaFile.id, MediaItem.kind == "movie")
            .exists()
        )
        depth = (
            select(VideoTrack.bit_depth)
            .where(VideoTrack.media_file_id == MediaFile.id)
            .order_by(VideoTrack.stream_index)
            .limit(1)
            .scalar_subquery()
        )
        row = (
            await session.execute(select(MediaFile, movie, depth).where(MediaFile.id == media_id, _eligible()))
        ).first()
        if row is None:
            return None
        await session.commit()
        file, portrait, bits = row
        with activity.track("thumbnail", file_id=media_id, queue="thumbnail"):
            generated = await _capture(file, portrait, bits or 8)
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
                    thumbnail_path=generated or file.thumbnail_path,
                    thumbnail_retry_at=None if generated else utcnow() + timedelta(hours=6),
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
    if indexing or activity.queues["probe"].remaining:
        return 0
    async with async_session_maker() as session:
        query = select(MediaFile.id).where(MediaFile.id > _cursor, MediaFile.thumbnail_path.is_(None), _eligible())
        ids = list(await session.scalars(query.order_by(MediaFile.id).limit(64)))
        progress = activity.queues["thumbnail"]
        if len(ids) < 64:
            progress.observe(len(ids))
        elif progress.needs_sample(len(ids), 10):
            progress.observe(await session.scalar(query.with_only_columns(func.count(MediaFile.id))) or 0)

    async def fill(media_id: int) -> None:
        async with async_session_maker() as session:
            await thumbnail_for_file(session, media_id)

    for batch in batched(ids, video_budget.limit):
        if video_budget.playing or indexing or activity.queues["probe"].remaining:
            return 0
        scheduler = get_transcoder().scheduler
        await scheduler.sample(background=True)
        if scheduler.pressure.critical or scheduler.jobs or video_budget.playing:
            return 0
        if scheduler.pressure.high:
            for i in batch:
                if video_budget.playing or scheduler.jobs:
                    return 0
                await fill(i)
        else:
            await asyncio.gather(*(fill(i) for i in batch))
    _cursor = ids[-1] if ids else 0
    return len(ids)
