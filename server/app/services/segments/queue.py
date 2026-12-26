"""Resumable, single-API-worker queue. Only the coordinator writes analysis rows."""

import asyncio
import logging
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.database import async_session_maker
from app.models import Library, MediaFile, MediaItem, MediaItemFile
from app.models.segments import Analysis, AnalysisConfig, DetectionSettings, MediaSegment
from app.services import activity
from app.services.catalogue import visible_media_filter
from app.services.jobs import JobExecutionRecord, finish_background_run, start_background_run
from app.services.scan_workers import video_budget
from app.services.transcoder import get_transcoder

from . import engine

# The player still requires explicit opt-in for each kind.
AUTOMATIC_KINDS = frozenset({"intro", "credits"})
INTRO_VERSION = "21"
CREDITS_VERSION = "22"
wake = asyncio.Event()
reserved: set[str] = set()
audio_unavailable = False
active: dict[tuple[int, str], str] = {}
log = logging.getLogger(__name__)


def stamp(file: MediaFile, kind: str) -> str:
    version = INTRO_VERSION if kind == "intro" else CREDITS_VERSION
    return f"{version}:{file.file_identity}:{file.file_size}:{file.file_modified_at}:{float(file.duration or 0)}"


def at_night(config: AnalysisConfig, hour: int) -> bool:
    return (hour - config.start) % 24 < ((config.end - config.start) % 24 or 24)


def enabled(config: AnalysisConfig, library: int, kind: str) -> bool:
    return (
        config.enabled
        and (not config.libraries or library in config.libraries)
        and (config.intros if kind == "intro" else config.credits)
    )


async def read_segments(db: AsyncSession, file: MediaFile) -> list[MediaSegment]:
    settings = await db.get(DetectionSettings, 1)
    if not settings or not settings.config.get("enabled"):
        return []
    cfg = AnalysisConfig.model_validate(settings.config)
    rows = await db.execute(
        select(Analysis.kind, Analysis.segments, MediaItem.metadata_library_id, Analysis.version)
        .join(MediaItemFile, MediaItemFile.media_file_id == Analysis.file_id)
        .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
        .where(Analysis.file_id == file.id, Analysis.state == "done")
    )
    result = {}
    for kind, segments, lib, version in rows:
        if version != stamp(file, kind):
            continue
        if lib is not None and enabled(cfg, lib, kind):
            for raw in segments:
                segment = MediaSegment.model_validate(raw)
                segment.automatic = segment.automatic and kind in AUTOMATIC_KINDS
                result[segment.start_ms] = segment
    return sorted(result.values(), key=lambda x: x.start_ms)


async def inventory(db: AsyncSession, query):
    last = 0
    while True:
        rows = (await db.execute(query.where(MediaFile.id > last).limit(500))).all()
        if not rows:
            return
        for row in rows:
            if row[0].id > last:
                last = row[0].id
                yield row


async def discover(db: AsyncSession, settings: DetectionSettings, cfg: AnalysisConfig):
    # No fingerprint or media payloads in the inventory pass.
    existing = {
        (i, k): (v, s, e)
        for i, k, v, s, e in await db.execute(
            select(Analysis.file_id, Analysis.kind, Analysis.version, Analysis.season, Analysis.episode)
        )
    }
    query = (
        select(
            MediaFile,
            MediaItem.kind,
            MediaItem.metadata_library_id,
            MediaItem.series_id,
            MediaItem.season_number,
            MediaItem.episode_number,
        )
        .join(MediaItemFile, MediaItemFile.media_file_id == MediaFile.id)
        .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
        .join(Library, Library.id == MediaItem.metadata_library_id)
        .where(
            Library.enabled, visible_media_filter(), MediaItem.kind.in_(["episode", "movie"]), MediaFile.duration > 30
        )
        .options(
            load_only(
                MediaFile.id,
                MediaFile.file_identity,
                MediaFile.file_size,
                MediaFile.duration,
                MediaFile.file_modified_at,
                MediaFile.created_at,
            )
        )
        .order_by(MediaFile.id, MediaItem.id)
    )
    async for file, kind, lib, series, season_number, episode in inventory(db, query):
        group = f"{series}/{season_number}" if series and kind == "episode" and season_number is not None else ""
        for feature in ["intro", "credits"]:
            if (
                lib is None
                or not enabled(cfg, lib, feature)
                or (feature == "intro" and (not group or season_number is None or episode is None))
            ):
                continue
            key = (file.id, feature)
            version = stamp(file, feature)
            prior = existing.pop(key, None)
            if prior == (version, group, episode or 0):
                continue
            if prior:
                await db.execute(delete(Analysis).where(Analysis.file_id == file.id, Analysis.kind == feature))
            db.add(
                Analysis(
                    file_id=file.id,
                    kind=feature,
                    version=version,
                    season=group,
                    episode=episode or 0,
                    priority=int(
                        settings.expedite or file.created_at.replace(tzinfo=UTC).timestamp() >= int(settings.activated)
                    ),
                    rank=int(episode in (2, 3, 4)),
                    state="pending",
                    fingerprint=None,
                    segments=[],
                    error=None,
                    elapsed=0,
                    device="",
                )
            )
        if len(db.new) >= 500:
            await db.commit()
            if wake.is_set():
                return
    for feature in ["intro", "credits"]:
        stale = [i for i, k in existing if k == feature]
        for offset in range(0, len(stale), 500):
            await db.execute(
                delete(Analysis).where(Analysis.file_id.in_(stale[offset : offset + 500]), Analysis.kind == feature)
            )
    if settings.expedite:
        await db.execute(
            update(DetectionSettings)
            .where(DetectionSettings.id == 1, DetectionSettings.generation == settings.generation)
            .values(expedite=False)
        )
    await db.commit()


def gpu(cfg: AnalysisConfig):
    scheduler = get_transcoder().scheduler
    if cfg.acceleration == "cpu" or scheduler.jobs:
        return None
    hw = scheduler.hardware
    for d in hw.devices:
        rule = scheduler.policy.devices.get(d.physical_id)
        reading = scheduler.readings.get(d.physical_id)
        if d.physical_id in reserved or scheduler.failed.get(d.id, 0) > monotonic():
            continue
        if hw.selected_device not in ("auto", d.id) or (rule and not rule.enabled):
            continue
        if reading and (reading.offline or reading.sessions or (reading.busy or 0) > 65):
            continue
        if d.type in ("vaapi", "nvidia", "qsv", "amf"):
            return d
    return None


async def group(db: AsyncSession, row: Analysis):
    # Only intro fingerprints compare neighbouring episodes in manifest order.
    scope = Analysis.season == row.season if row.season and row.kind == "intro" else Analysis.file_id == row.file_id
    query = (
        select(Analysis, MediaFile)
        .join(MediaFile, MediaFile.id == Analysis.file_id)
        .where(Analysis.kind == row.kind, scope, visible_media_filter())
        .order_by(Analysis.episode, Analysis.file_id)
    )
    return [(job, source) for job, source in await db.execute(query) if job.version == stamp(source, job.kind)]


async def process(row: Analysis, file: MediaFile, cfg: AnalysisConfig, generation: int):
    key = (row.file_id, row.kind)
    async with async_session_maker() as db:
        settings = await db.get(DetectionSettings, 1)
        if not settings or settings.generation != generation or stamp(file, row.kind) != row.version:
            return
        batch_rows = await group(db, row)
    if not any(j.file_id == row.file_id and j.version == row.version and j.state == "pending" for j, _ in batch_rows):
        return

    def snapshot(rows):
        return [(j.file_id, j.version, j.season, j.episode, f.file_path) for j, f in rows]

    device = gpu(cfg) if row.kind == "credits" and cfg.acceleration != "cpu" else None
    if device:
        reserved.add(device.physical_id)
    active[key] = device.name if device else "CPU"
    start = monotonic()
    try:
        try:
            available = await asyncio.to_thread(lambda: [f for _, f in batch_rows if Path(f.file_path).is_file()])
            results = (
                await engine.analyze(
                    available, row.kind, row.season, device, {j.file_id: j.episode for j, _ in batch_rows}
                )
                if available
                else {}
            )
            for job, _ in batch_rows:
                if job.file_id not in results:
                    results[job.file_id] = engine.Result([], "Media file unavailable")
        except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
            log.warning("Segment detection failed for %s: %s", key, exc)
            message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            results = {j.file_id: engine.Result([], message[:160]) for j, _ in batch_rows}
        elapsed = (monotonic() - start) / len(batch_rows)
        async with async_session_maker() as db:
            settings = await db.get(DetectionSettings, 1)
            if not settings or settings.generation != generation:
                return
            current = await group(db, row)
            if snapshot(current) != snapshot(batch_rows):
                return
            for job, _ in current:
                result = results[job.file_id]
                if result.error and job.state == "done":
                    continue
                job.state = "error" if result.error else "done"
                job.error = result.error
                job.segments = [part.model_dump() for part in result.segments]
                job.fingerprint = None
                job.elapsed = elapsed
                job.device = active[key]
            await db.commit()
            return next((job.error for job, _ in current if job.error), None)
    finally:
        if device:
            reserved.discard(device.physical_id)
        active.pop(key, None)


async def next_jobs(db: AsyncSession, cfg: AnalysisConfig):
    query = (
        select(Analysis, MediaFile)
        .join(MediaFile, MediaFile.id == Analysis.file_id)
        .where(Analysis.state == "pending", visible_media_filter())
    )
    if not at_night(cfg, datetime.now().hour):
        query = query.where(Analysis.priority > 0)
    query = query.order_by(
        Analysis.priority.desc(),
        Analysis.season.desc(),
        Analysis.rank.desc(),
        Analysis.episode.desc(),
        Analysis.file_id.desc(),
    )
    jobs = []
    seasons = set()
    for row, file in await db.execute(query.limit(64)):
        if stamp(file, row.kind) != row.version or (row.season, row.kind) in seasons:
            continue
        if row.season and row.kind == "intro":
            seasons.add((row.season, row.kind))
        jobs.append((row, file))
        if len(jobs) >= min(video_budget.limit, cfg.workers):
            break
    return jobs


async def batch(jobs, cfg, generation):
    tasks = [asyncio.create_task(process(row, file, cfg, generation)) for row, file in jobs]
    video_budget.active += len(tasks)
    try:
        pending = set(tasks)
        while pending and not (wake.is_set() or video_budget.playing or get_transcoder().scheduler.jobs):
            _, pending = await asyncio.wait(pending, timeout=0.5)
    finally:
        for task in tasks:
            task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        video_budget.active -= len(tasks)
        video_budget.changed.set()
    for result in results:
        if isinstance(result, Exception):
            raise result
    return next((result for result in results if isinstance(result, str)), None)


async def monitor_segments():
    global audio_unavailable
    revision = -1
    cfg = AnalysisConfig()
    refresh = 0.0
    run: JobExecutionRecord | None = None
    while True:
        try:
            if wake.is_set():
                refresh = 0
                wake.clear()
            async with async_session_maker() as db:
                settings = await db.get(DetectionSettings, 1)
                cfg = AnalysisConfig.model_validate(settings.config) if settings else AnalysisConfig()
                jobs = []
                if (
                    settings
                    and cfg.enabled
                    and not cfg.paused
                    and not video_budget.playing
                    and not get_transcoder().scheduler.jobs
                ):
                    if monotonic() >= refresh or (revision != activity.revision and monotonic() >= refresh - 270):
                        audio_unavailable = not await engine.chromaprint_available()
                        revision = activity.revision
                        await discover(db, settings, cfg)
                        refresh = monotonic() + 300
                    if video_budget.active == 0 and not wake.is_set():
                        jobs = await next_jobs(db, cfg)
            if jobs and settings and not video_budget.active and not wake.is_set():
                if run is None:
                    run = start_background_run("segments", "admin.segments", "Intros and credits")
                with activity.track("segments"):
                    error = await batch(jobs, cfg, settings.generation)
                run.error = run.error or error
                continue
        except asyncio.CancelledError:
            if run is not None:
                finish_background_run(run, interrupted=True)
            raise
        except Exception as exc:
            if run is not None:
                run.error = type(exc).__name__
            log.exception("Media segment worker failed")
            refresh = 0
        if run is not None:
            finish_background_run(run, interrupted=cfg.paused or not cfg.enabled or video_budget.playing)
            run = None
        with suppress(TimeoutError):
            await asyncio.wait_for(wake.wait(), 10 if cfg.enabled else 60)
