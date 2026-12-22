"""Transactional metadata queue creation and generation deduplication."""

from itertools import batched

from sqlalchemy import and_, func, insert, or_, select, tuple_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.library import Library
from app.models.media_file import MediaFile
from app.models.metadata import MediaItem, MediaItemFile, MetadataJob
from app.services.library_paths import library_file_filter

from .http import utcnow


async def enqueue_metadata(
    session: AsyncSession, item: MediaItem, force: bool = False, mode: str = "unlocked", *, manual: bool = False
) -> MetadataJob:
    await session.flush()
    if force:
        await session.execute(
            update(MediaItem)
            .where(MediaItem.id == item.id)
            .values(generation=MediaItem.generation + 1, revision=MediaItem.revision + 1)
            .execution_options(synchronize_session=False)
        )
        await session.refresh(item)
    existing = await session.scalar(
        select(MetadataJob).where(MetadataJob.item_id == item.id, MetadataJob.generation == item.generation)
    )
    if existing:
        return existing
    if item.generation:
        await session.execute(
            update(MetadataJob)
            .where(
                MetadataJob.item_id == item.id,
                MetadataJob.generation < item.generation,
                MetadataJob.status == "pending",
            )
            .values(status="cancelled", error="Superseded metadata generation")
        )
    job = MetadataJob(
        item_id=item.id,
        generation=item.generation,
        mode=mode,
        manual=manual,
        status="pending",
        attempts=0,
        next_attempt_at=utcnow(),
    )
    if mode != "export":
        item.metadata_status = "pending"
    try:
        async with session.begin_nested():
            session.add(job)
            await session.flush()
    except IntegrityError:
        concurrent = await session.scalar(
            select(MetadataJob).where(MetadataJob.item_id == item.id, MetadataJob.generation == item.generation)
        )
        if concurrent is None:
            raise
        return concurrent
    return job


async def queue_nfo_export(session: AsyncSession, item: MediaItem) -> MetadataJob | None:
    """Persist an export beside the admin edit; the worker needs no provider request."""
    library = await session.get(Library, item.metadata_library_id) if item.metadata_library_id else None
    if library and library.metadata_export_nfo:
        return await enqueue_metadata(session, item, mode="export")
    return None


def _unmatched(library_id: int):
    locks = func.json_each(MediaItem.locked_fields).table_valued("value")
    return and_(
        MediaItem.metadata_library_id == library_id,
        MediaItem.kind.in_(("movie", "series")),
        MediaItem.metadata_status == "needs_identification",
        MediaItem.locked.is_(False),
        ~select(locks.c.value).where(locks.c.value == "provider_ids").exists(),
        MediaItem.provider_data["detached"].as_boolean().is_not(True),
        MediaItem.provider_ids == {},
        ~select(MetadataJob.id)
        .where(MetadataJob.item_id == MediaItem.id, MetadataJob.status.in_(("pending", "running")))
        .exists(),
    )


async def unmatched_before_scan(session: AsyncSession, library: Library) -> list[tuple[int, int]]:
    """Exclude first attempts and jobs still active when this scan began."""
    if not library.enabled:
        return []
    rows = await session.execute(select(MediaItem.id, MediaItem.generation).where(_unmatched(library.id)))
    return list(rows.tuples())


async def enqueue_scan_retries(session: AsyncSession, library: Library, unmatched: list[tuple[int, int]]) -> int:
    """Claim each still-unmatched root once, in the transaction marking missing files."""
    if not unmatched:
        return 0
    linked = aliased(MediaItem)
    available = (
        select(MediaItemFile.item_id)
        .join(linked, linked.id == MediaItemFile.item_id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            or_(linked.id == MediaItem.id, linked.series_id == MediaItem.id),
            MediaFile.deleted_at.is_(None),
            MediaFile.trailer_for.is_(None),
            library_file_filter(library.paths),
        )
        .exists()
    )
    queued = 0
    for batch in batched(unmatched, 400):
        claimed = await session.execute(
            update(MediaItem)
            .where(
                tuple_(MediaItem.id, MediaItem.generation).in_(batch),
                _unmatched(library.id),
                available,
                select(Library.id)
                .where(Library.id == library.id, Library.enabled.is_(True), Library.path == library.path)
                .exists(),
            )
            .values(generation=MediaItem.generation + 1, revision=MediaItem.revision + 1, metadata_status="pending")
            .returning(MediaItem.id, MediaItem.generation)
        )
        jobs = [{"item_id": item_id, "generation": generation} for item_id, generation in claimed]
        if jobs:
            await session.execute(insert(MetadataJob), jobs)
            queued += len(jobs)
    return queued


async def enqueue_library_refresh(session: AsyncSession, library_id: int) -> int:
    """Claim catalogue roots together so repeated clicks cannot duplicate active refreshes."""
    from app.services.item_catalogue import visible_item_filter

    active = (
        select(MetadataJob.id)
        .where(
            MetadataJob.item_id == MediaItem.id,
            MetadataJob.generation == MediaItem.generation,
            MetadataJob.status.in_(("pending", "running")),
            MetadataJob.manual.is_(True),
            MetadataJob.mode == "unlocked",
            or_(MediaItem.kind != "series", MetadataJob.recursive.is_(True)),
        )
        .exists()
    )
    claimed = await session.execute(
        update(MediaItem)
        .where(
            MediaItem.kind.in_(("movie", "series", "collection")),
            or_(MediaItem.kind != "collection", MediaItem.provider_ids["tmdb"].as_string().is_not(None)),
            MediaItem.provider_data["detached"].as_boolean().is_not(True),
            visible_item_filter(library_id),
            ~active,
        )
        .values(generation=MediaItem.generation + 1, revision=MediaItem.revision + 1, metadata_status="pending")
        .returning(MediaItem.id, MediaItem.generation, MediaItem.kind)
        .execution_options(synchronize_session=False)
    )
    count = 0
    for batch in batched(claimed, 400):
        await session.execute(
            update(MetadataJob)
            .where(MetadataJob.item_id.in_([row.id for row in batch]), MetadataJob.status == "pending")
            .values(status="cancelled", error="Superseded metadata generation")
        )
        # Shared collections must never pull in members from another library.
        jobs = [
            {
                "item_id": item_id,
                "generation": generation,
                "manual": True,
                "mode": "unlocked",
                "recursive": kind == "series",
            }
            for item_id, generation, kind in batch
        ]
        await session.execute(insert(MetadataJob), jobs)
        count += len(jobs)
    return count
