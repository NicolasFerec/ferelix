"""Scheduler integration for durable discovery and periodic editorial refresh."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, case, func, or_, select

from app.database import async_session_maker
from app.models import Library, MediaFile, MediaItem, MediaItemFile, MetadataJob, PlaybackSession, PlaybackSessionStatus
from app.services.item_discovery import discover_items
from app.services.media_names import EPISODES
from app.services.metadata import enqueue_metadata, process_metadata_jobs
from app.services.metadata.engine import _NETWORK_WORKERS, process_episode_images
from app.services.scan_workers import video_budget
from app.services.thumbnails import fill_thumbnails

logger = logging.getLogger(__name__)


def misplaced_episode():
    """Flag unresolved episode filenames in movie libraries without changing their identity."""
    return and_(
        Library.library_type == "movie",
        MediaItem.kind == "movie",
        MediaItem.metadata_status == "needs_identification",
        MediaItem.provider_data["detached"].as_boolean().is_not(True),
        func.coalesce(MediaItem.provider_data["discovery"]["title"].as_string(), MediaItem.title).regexp_match(
            EPISODES.pattern
        ),
    )


def _legacy_movie_retry():
    # Earlier releases only checked localized/original titles. Retry that specific
    # rejection once, with a known year and runtime, under the normal queue limit.
    return and_(
        Library.metadata_profile == "standard",
        Library.metadata_refresh_days == 0,
        MediaItem.kind == "movie",
        MediaItem.metadata_status == "needs_identification",
        MediaItem.provider_data["year"].as_integer().is_not(None),
        MediaItem.provider_data["legacy_retry"].as_boolean().is_not(True),
        MediaItem.provider_ids["tmdb"].as_string().is_(None),
        select(MetadataJob.id)
        .where(
            MetadataJob.item_id == MediaItem.id,
            MetadataJob.generation == MediaItem.generation,
            MetadataJob.status == "needs_identification",
            MetadataJob.manual.is_(False),
            MetadataJob.error == "Choose the matching work; automatic identification is ambiguous",
        )
        .exists(),
        select(MediaItemFile.item_id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            MediaItemFile.item_id == MediaItem.id,
            MediaFile.deleted_at.is_(None),
            MediaFile.duration > 0,
        )
        .exists(),
    )


async def enqueue_due_metadata(limit: int = 20) -> int:
    now = datetime.now(UTC).replace(tzinfo=None)
    async with async_session_maker() as session:
        latest = select(MetadataJob.item_id, func.max(MetadataJob.updated_at).label("last_attempt"))
        latest = latest.group_by(MetadataJob.item_id).subquery()
        active = (
            select(MetadataJob.id)
            .where(MetadataJob.item_id == MediaItem.id, MetadataJob.status.in_(("pending", "running")))
            .exists()
        )
        # Ordered SQL cutoffs avoid repeatedly loading the first page of non-due items.
        count = MediaItem.provider_data["unmatched_count"].as_integer()
        cutoff = case(
            *((Library.metadata_refresh_days == days, now - timedelta(days=days)) for days in (1, 7, 30, 90)),
            (
                MediaItem.metadata_status == "needs_identification",
                case(
                    (count >= 4, now - timedelta(days=30)),
                    (count == 3, now - timedelta(days=14)),
                    (count == 2, now - timedelta(days=7)),
                    else_=now - timedelta(days=1),
                ),
            ),
            (MediaItem.metadata_status.in_(("error", "partial")), now - timedelta(days=1)),
            (
                MediaItem.kind == "series",
                case(
                    (MediaItem.provider_data["series_ended"].as_boolean().is_(True), now - timedelta(days=30)),
                    else_=now - timedelta(days=1),
                ),
            ),
            (
                (MediaItem.kind == "movie") & (MediaItem.release_date < now.date() - timedelta(days=365)),
                now - timedelta(days=90),
            ),
            else_=now - timedelta(days=7),
        )
        items = list(
            await session.scalars(
                select(MediaItem)
                .join(Library, Library.id == MediaItem.metadata_library_id)
                .outerjoin(latest, latest.c.item_id == MediaItem.id)
                .where(
                    Library.enabled.is_(True),
                    Library.metadata_refresh_days != -1,
                    MediaItem.kind.in_(("movie", "series", "collection")),
                    MediaItem.locked.is_(False),
                    MediaItem.provider_data["detached"].as_boolean().is_not(True),
                    ~active,
                    or_(
                        Library.metadata_refresh_days != 0,
                        ~misplaced_episode(),
                        MediaItem.provider_data["year"].as_integer().is_not(None),
                    ),
                    or_(func.coalesce(latest.c.last_attempt, MediaItem.updated_at) < cutoff, _legacy_movie_retry()),
                )
                .order_by(latest.c.last_attempt.asc().nullsfirst(), MediaItem.id)
                .limit(limit)
            )
        )
        for item in items:
            if item.kind == "movie" and item.metadata_status == "needs_identification":
                item.provider_data = {**item.provider_data, "legacy_retry": True}
            await enqueue_metadata(session, item, force=True)
        await session.commit()
        return len(items)


async def check_playback() -> int:
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=45)
    async with async_session_maker() as session:
        active = await session.scalar(
            select(PlaybackSession.id)
            .where(
                PlaybackSession.status == PlaybackSessionStatus.ACTIVE,
                PlaybackSession.is_paused.is_(False),
                PlaybackSession.last_heartbeat_at >= cutoff,
            )
            .limit(1)
        )
    video_budget.playback(active is not None)
    return 0


async def metadata_tick() -> None:
    await enqueue_due_metadata()


async def _consume(operation: Callable[[], Awaitable[int]], idle: float) -> None:
    while True:
        try:
            work = await operation()
        except Exception:
            logger.exception("Maintenance failed in %s, will retry", operation.__name__)
            work = 0
        await asyncio.sleep(0.05 if work else idle)


def start_consumers() -> list[asyncio.Task[None]]:
    # Independent slots accept manual work as soon as any request finishes.
    return [
        asyncio.create_task(_consume(operation, idle), name=operation.__name__)
        for operation, idle in [
            (check_playback, 5),
            (discover_items, 5),
            *[(process_metadata_jobs, 1)] * _NETWORK_WORKERS,
            (process_episode_images, 2),
            (fill_thumbnails, 10),
        ]
    ]
