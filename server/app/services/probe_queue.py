"""One durable technical-analysis request per physical file, shared with playback."""

import asyncio
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database import async_session_maker
from app.models import MediaFile, MediaItem, MediaItemFile
from app.services import activity, scanner
from app.services.catalogue import available_file_filter
from app.services.scan_workers import indexing, recent_items, video_budget

_inflight: dict[str, asyncio.Task[None]] = {}


async def _analyze(factory, media_id: int, token: str, path: Path) -> None:
    try:
        info = await asyncio.to_thread(path.stat)
    except OSError as exc:
        async with factory() as session:
            await session.execute(
                update(MediaFile)
                .where(MediaFile.id == media_id, MediaFile.pending_probe == token, MediaFile.file_path == str(path))
                .values(pending_probe=None, scan_error=str(exc)[:500], last_scan_attempt_at=func.now())
            )
            await session.commit()
        return
    _, result = await scanner._probe(path, media_id)
    try:
        current = await asyncio.to_thread(path.stat)
    except OSError:
        return
    if (info.st_ino, info.st_size, info.st_mtime_ns) != (current.st_ino, current.st_size, current.st_mtime_ns):
        return
    async with factory() as session:
        # Acquire the SQLite writer only after I/O. A concurrent rescan, move or
        # deletion invalidates the ticket, even if the same ID is reused.
        row = await session.scalar(
            update(MediaFile)
            .where(
                MediaFile.id == media_id,
                MediaFile.file_path == str(path),
                MediaFile.pending_probe == token,
                MediaFile.deleted_at.is_(None),
            )
            .values(pending_probe=None)
            .returning(MediaFile)
        )
        if row is None:
            return
        stats: dict[str, int | bool] = dict.fromkeys(("new", "restored", "updated", "failed"), 0)
        await scanner._persist_probes(
            session, [(path, info, row, result)], stats, {path: row.trailer_for} if row.trailer_for else {}
        )
        activity.queues["probe"].finish()


async def _run(factory, media_id: int, token: str, path: str) -> None:
    task = _inflight.get(token)
    if task is None:
        task = asyncio.create_task(_analyze(factory, media_id, token, Path(path)))
        _inflight[token] = task
        task.add_done_callback(lambda _: _inflight.pop(token, None))
    await asyncio.shield(task)


async def ensure_probed(session: AsyncSession, media_id: int) -> None:
    """Interactive callers join only the requested file, even during indexing."""
    query = select(MediaFile.pending_probe, MediaFile.file_path).where(
        MediaFile.id == media_id, MediaFile.pending_probe.is_not(None), available_file_filter()
    )
    for _ in range(2):
        row = (await session.execute(query)).first()
        if not row:
            return
        await session.commit()
        await _run(async_sessionmaker(session.bind, expire_on_commit=False), media_id, row.pending_probe, row.file_path)
    if await session.scalar(query):
        raise HTTPException(409, "Media file changed during analysis. Retry playback.")


async def process_probes(factory=async_session_maker) -> int:
    if indexing:
        return 0
    limit = video_budget.limit
    async with factory() as session:
        query = select(MediaFile.id, MediaFile.pending_probe, MediaFile.file_path).where(
            MediaFile.pending_probe.is_not(None), available_file_filter()
        )
        priority = recent_items()
        rows = []
        if priority:
            requested = (
                select(MediaItemFile.media_file_id)
                .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
                .where(MediaItem.id.in_(priority) | MediaItem.series_id.in_(priority))
            )
            rows = list(
                (
                    await session.execute(query.where(MediaFile.id.in_(requested)).order_by(MediaFile.id).limit(limit))
                ).all()
            )
        if len(rows) < limit:
            rest = query.where(MediaFile.id.not_in([row.id for row in rows])) if rows else query
            rows.extend((await session.execute(rest.order_by(MediaFile.id).limit(limit - len(rows)))).all())
        progress = activity.queues["probe"]
        if len(rows) < limit:
            progress.observe(len(rows))
        elif progress.needs_sample(limit, 10):
            progress.observe(await session.scalar(query.with_only_columns(func.count(MediaFile.id))) or 0)
    await asyncio.gather(*(_run(factory, row.id, row.pending_probe, row.file_path) for row in rows))
    return len(rows)
