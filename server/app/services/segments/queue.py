"""Resumable, single-API-worker queue. Only the coordinator writes analysis rows."""

import asyncio
import logging
from collections import Counter
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, time

from sqlalchemy import and_, case, delete, func, literal, or_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only

from app.database import async_session_maker
from app.models import Library, MediaFile, MediaItem, MediaItemFile
from app.models.segments import KINDS, Analysis, AnalysisConfig, DetectionSettings, MediaSegment, SegmentKind
from app.services import activity
from app.services.catalogue import visible_media_filter
from app.services.jobs import JobExecutionRecord, finish_background_run, start_background_run
from app.services.scan_workers import video_budget
from app.services.transcoder import get_transcoder

from . import engine
from .skipper14 import timing
from .version import same_version

# The player still requires explicit opt-in for each kind.
AUTOMATIC_KINDS = frozenset({"intro", "credits"})
MANUAL = 2  # 0 = nightly backlog, 1 = new or expedited, 2 = explicit item request
INTRO_VERSION = "23"
CREDITS_VERSION = "22"
wake = asyncio.Event()
interrupt: set[str] = set()


def notify(*kinds: str) -> None:
    interrupt.update(kinds)
    wake.set()


audio_unavailable = False
active: dict[tuple[int, str], str] = {}
log = logging.getLogger(__name__)


def stamp(file: MediaFile, kind: str) -> str:
    version = INTRO_VERSION if kind == "intro" else CREDITS_VERSION
    return f"{version}:{file.file_identity}:{file.file_size}:{file.file_modified_at}:{float(file.duration or 0)}"


def at_night(config: AnalysisConfig, hour: int) -> bool:
    return (hour - config.start) % 24 < ((config.end - config.start) % 24 or 24)


async def invalidate_scope(db: AsyncSession) -> None:
    await db.execute(update(DetectionSettings).values(generation=DetectionSettings.generation + 1))


async def ensure_settings(db: AsyncSession) -> DetectionSettings:
    settings = await db.get(DetectionSettings, 1)
    if settings is None:
        # Start the catch-up window once. Restarts must not reclassify new arrivals as backlog.
        await db.execute(
            insert(DetectionSettings)
            .values(id=1, config=AnalysisConfig().model_dump(), activated=time())
            .on_conflict_do_nothing()
        )
        await db.commit()
        settings = await db.get_one(DetectionSettings, 1)
    return settings


def library_enabled(cfg: AnalysisConfig, kind: SegmentKind):
    default = cfg.intros if kind == "intro" else cfg.credits
    override = Library.detect_intros if kind == "intro" else Library.detect_credits
    inherited = and_(literal(default), Library.id.in_(cfg.libraries)) if cfg.libraries else default
    applicable = Library.library_type != "movie" if kind == "intro" else literal(True)
    return and_(literal(cfg.enabled), Library.enabled, applicable, func.coalesce(override, inherited))


def eligible(cfg: AnalysisConfig):
    # Use the same rule for dispatch, playback and destructive operations. Cached
    # entries outside this scope remain dormant until their library opts back in.
    return (
        select(1)
        .select_from(MediaItemFile)
        .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
        .join(Library, Library.id == MediaItem.metadata_library_id)
        .where(
            MediaItemFile.media_file_id == Analysis.file_id,
            or_(
                and_(
                    Analysis.kind == "intro",
                    MediaItem.kind == "episode",
                    MediaItem.series_id.is_not(None),
                    MediaItem.season_number.is_not(None),
                    MediaItem.episode_number.is_not(None),
                    library_enabled(cfg, "intro"),
                ),
                and_(
                    Analysis.kind == "credits",
                    MediaItem.kind.in_(("movie", "episode")),
                    library_enabled(cfg, "credits"),
                ),
            ),
        )
        .correlate(Analysis)
        .exists()
    )


async def read_segments(db: AsyncSession, file: MediaFile) -> list[MediaSegment]:
    settings = await db.get(DetectionSettings, 1)
    if not settings:
        return []
    cfg = AnalysisConfig.model_validate(settings.config)
    if not cfg.enabled:
        return []
    # The queue state tracks the latest attempt. Playback uses the last successful result for this version.
    rows = await db.execute(
        select(Analysis.kind, Analysis.segments, Analysis.version, Analysis.check_chapter).where(
            Analysis.file_id == file.id,
            eligible(cfg),
        )
    )
    result = {}
    for kind, segments, version, unchecked in rows:
        if not same_version(version, stamp(file, kind)):
            continue
        for raw in segments:
            segment = MediaSegment.model_validate(raw)
            segment.automatic = segment.automatic and not unchecked and kind in AUTOMATIC_KINDS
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


def inventory_query(cfg: AnalysisConfig):
    return (
        select(
            MediaFile,
            MediaItem.kind,
            library_enabled(cfg, "intro"),
            library_enabled(cfg, "credits"),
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


async def enqueue_item(db: AsyncSession, item: MediaItem, cfg: AnalysisConfig) -> dict[str, int]:
    """Only queue local files under the requested hierarchy. Never resume the backlog."""
    scope = {
        "movie": MediaItem.id == item.id,
        "series": MediaItem.series_id == item.id,
        "season": MediaItem.parent_id == item.id,
    }[item.kind]
    query = inventory_query(cfg).where(
        scope,
        MediaItem.metadata_library_id == item.metadata_library_id,
        MediaItem.kind == ("movie" if item.kind == "movie" else "episode"),
    )
    counts = {"intro": 0, "credits": 0}
    rows = []
    async for file, kind, intros, credits, series, number, episode in inventory(db, query):
        season = f"{series}/{number}" if series and kind == "episode" and number is not None else ""
        for feature, allowed in (("intro", intros and season and episode is not None), ("credits", credits)):
            if not allowed:
                continue
            rows.append({
                "file_id": file.id,
                "kind": feature,
                "version": stamp(file, feature),
                "season": season,
                "episode": episode or 0,
                "priority": MANUAL,
                "rank": int(episode in (2, 3, 4)),
                "state": "pending",
            })
            counts[feature] += 1
    if rows:
        stmt = insert(Analysis)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[Analysis.file_id, Analysis.kind],
                set_={
                    **{
                        k: getattr(stmt.excluded, k)
                        for k in ("version", "season", "episode", "priority", "rank", "state")
                    },
                    "error": None,
                    "elapsed": 0,
                    "device": "",
                    "recovery_only": False,
                    "fingerprint": None,
                    "segments": case(
                        (func.ferelix_same_segment_version(Analysis.version, stmt.excluded.version), Analysis.segments),
                        else_=stmt.excluded.segments,
                    ),
                },
            ),
            rows,
        )
    return counts


async def discover(db: AsyncSession, settings: DetectionSettings, cfg: AnalysisConfig):
    invalidated: Counter[str] = Counter()

    async def commit_batch():
        await db.commit()
        if invalidated:
            log.info("Segment analyses invalidated by discovery: %s", dict(invalidated))
            invalidated.clear()

    # No fingerprint or media payloads in the inventory pass.
    existing = {
        (i, k): (v, s, e)
        for i, k, v, s, e in await db.execute(
            select(Analysis.file_id, Analysis.kind, Analysis.version, Analysis.season, Analysis.episode)
        )
    }
    query = inventory_query(cfg)
    async for file, kind, intros, credits, series, season_number, episode in inventory(db, query):
        if video_budget.playing:
            await commit_batch()
            return
        group = f"{series}/{season_number}" if series and kind == "episode" and season_number is not None else ""
        for feature, allowed in (("intro", intros), ("credits", credits)):
            if not allowed or (feature == "intro" and (not group or season_number is None or episode is None)):
                continue
            key = (file.id, feature)
            version = stamp(file, feature)
            prior = existing.pop(key, None)
            if prior:
                previous, season, number = prior
                if (season, number) != (group, episode or 0):
                    reason = "episode mapping"
                elif previous.partition(":")[0] != version.partition(":")[0]:
                    reason = "detector version"
                elif not same_version(previous, version):
                    reason = "file changed"
                else:
                    continue
                invalidated[f"{feature}: {reason}"] += 1
                await db.execute(delete(Analysis).where(Analysis.file_id == file.id, Analysis.kind == feature))
            db.add(
                Analysis(
                    file_id=file.id,
                    kind=feature,
                    version=version,
                    season=group,
                    episode=episode or 0,
                    priority=int(
                        (settings.expedite and settings.expedite_kind in (None, feature))
                        or file.created_at.replace(tzinfo=UTC).timestamp() >= settings.activated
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
            await commit_batch()
            if wake.is_set():
                return
    # Disabled features keep their cache. File deletion cascades to analysis rows.
    if settings.expedite and not wake.is_set():
        await db.execute(
            update(DetectionSettings)
            .where(DetectionSettings.id == 1, DetectionSettings.generation == settings.generation)
            .values(expedite=False, expedite_kind=None)
        )
    await commit_batch()


async def capacity(cfg):
    limit = min(video_budget.limit, cfg.workers)
    return await get_transcoder().scheduler.analysis_capacity(limit, cfg.acceleration == "cpu")


async def group(db: AsyncSession, row: Analysis, cfg: AnalysisConfig | None = None):
    # Only intro fingerprints compare neighbouring episodes in manifest order.
    scope = Analysis.season == row.season if row.season and row.kind == "intro" else Analysis.file_id == row.file_id
    query = (
        select(Analysis, MediaFile)
        .join(MediaFile, MediaFile.id == Analysis.file_id)
        .where(Analysis.kind == row.kind, scope, visible_media_filter(), eligible(cfg or AnalysisConfig()))
        .order_by(Analysis.episode, Analysis.file_id)
    )
    if row.priority == MANUAL:
        query = query.where(Analysis.priority == MANUAL)
    return [
        (job, source) for job, source in await db.execute(query) if same_version(job.version, stamp(source, job.kind))
    ]


async def neighbours(db, season, cfg):
    series, _, number = season.partition("/")
    if not series.isdigit() or not number.isdigit() or not int(number):
        return []
    adjacent = [f"{series}/{n}" for n in (int(number) - 1, int(number) + 1) if n > 0]
    query = (
        select(Analysis, MediaFile)
        .join(MediaFile, MediaFile.id == Analysis.file_id)
        .where(
            Analysis.season.in_(adjacent),
            Analysis.kind == "intro",
            Analysis.state == "done",
            Analysis.check_chapter.is_(False),
            visible_media_filter(),
            eligible(cfg),
        )
        .order_by(Analysis.episode, Analysis.season, Analysis.file_id)
    )
    return [
        (job, f) for job, f in await db.execute(query) if job.segments and same_version(job.version, stamp(f, "intro"))
    ]


async def fill_gaps(batch_rows, results, device, cfg):
    targets, refs = [], []
    seen = set()

    def add_reference(job, file, segments):
        key = job.season, job.episode
        if key in seen or not segments or len(refs) >= 4:
            return
        marker = segments[0]
        if (
            marker.kind == "intro"
            and marker.automatic
            and 0 <= marker.start_ms < marker.end_ms <= file.duration * 1000
            and 6000 <= marker.end_ms - marker.start_ms <= 240000
        ):
            seen.add(key)
            refs.append((file, False, [marker.start_ms / 1000, marker.end_ms / 1000]))

    # Probe new arrivals before previously unmatched episodes in the four pilot slots.
    for job, file in sorted(batch_rows, key=lambda pair: pair[0].state != "pending"):
        result = results.get(file.id)
        if not result or result.error:
            continue
        if result.segments:
            add_reference(job, file, result.segments)
        elif job.state in ("pending", "done") and (job.season, job.episode) not in seen:
            targets.append((file, job.episode == 1, None))
            seen.add((job.season, job.episode))
    if not targets:
        return
    if len(refs) < 2:
        async with async_session_maker() as db:
            for job, file in await neighbours(db, batch_rows[0][0].season, cfg):
                add_reference(job, file, [MediaSegment.model_validate(x) for x in job.segments])
    results.update(await engine.recover_intros(targets, refs, device))


async def analyze_batch(batch_rows, row, device, cfg):
    available = await asyncio.to_thread(lambda: [f for _, f in batch_rows if Path(f.file_path).is_file()])
    recovery_only = row.kind == "intro" and all(j.recovery_only or j.state == "done" for j, _ in batch_rows)
    if recovery_only:
        results = {f.id: engine.Result([]) for f in available}
    else:
        results = (
            await engine.analyze(available, row.kind, row.season, device, {j.file_id: j.episode for j, _ in batch_rows})
            if available
            else {}
        )
    if row.kind == "intro":
        for job, _ in batch_rows:
            if (
                job.segments
                and job.file_id in results
                and (job.state == "done" or (not results[job.file_id].segments and not results[job.file_id].error))
            ):
                results[job.file_id] = engine.Result([MediaSegment.model_validate(x) for x in job.segments])
        await fill_gaps(batch_rows, results, device, cfg)
    for job, _ in batch_rows:
        if job.file_id not in results:
            results[job.file_id] = engine.Result([], "Media file unavailable")
    return results


async def legacy_chapter(job: Analysis, file: MediaFile) -> bool:
    """V23 stored no source. Recheck named chapters, including adjusted edges."""
    try:
        chapters, _ = await timing.embedded(file)
        part = timing.chapter(chapters, file.duration, "intro")
    except OSError, ValueError, TimeoutError, KeyError, TypeError, RuntimeError, AttributeError:
        # If provenance is uncertain require fresh content evidence.
        return True
    if not part or not job.segments:
        return False
    marker = job.segments[0]
    return abs(marker["start_ms"] - part.start * 1000) <= 10000 and abs(marker["end_ms"] - part.end * 1000) <= 2000


def visible_analyses(cfg: AnalysisConfig):
    """Count only files the worker can dispatch, retaining dormant results."""
    return and_(eligible(cfg), visible_media_filter())


async def sample_progress(db: AsyncSession, cfg: AnalysisConfig) -> None:
    # Same scope as the detection dashboard. Errors are terminal attempts too.
    rows = await db.execute(
        select(Analysis.kind, func.sum(case((Analysis.state != "pending", 1), else_=0)), func.count())
        .join(MediaFile, MediaFile.id == Analysis.file_id)
        .where(visible_analyses(cfg))
        .group_by(Analysis.kind)
    )
    activity.segment_progress.clear()
    activity.segment_progress.update({f"segment_{kind}": (processed, total) for kind, processed, total in rows})


async def audit_chapters(rows, generation):
    # Probe outside the database transaction. A clean file keeps its original
    # marker and timings. The next queue iteration handles real detections.
    decisions = {}
    for job, file in rows:
        if job.check_chapter:
            decisions[job.file_id] = await legacy_chapter(job, file)
    async with async_session_maker() as db:
        settings = await db.get(DetectionSettings, 1)
        if not settings or settings.generation != generation:
            return
        finished = 0
        for job, _ in rows:
            if job.file_id not in decisions:
                continue
            values: dict = {"check_chapter": False}
            if decisions[job.file_id]:
                values.update(segments=[], state="pending", recovery_only=False)
            elif job.state == "pending" and job.priority == 0:
                values.update(state="done")
            changed = await db.scalar(
                update(Analysis)
                .where(
                    Analysis.kind == "intro",
                    Analysis.file_id == job.file_id,
                    Analysis.version == job.version,
                    Analysis.check_chapter,
                    Analysis.state == job.state,
                    Analysis.priority == job.priority,
                )
                .values(**values)
                .returning(Analysis.state)
            )
            if changed == "done":
                finished += 1
        await db.commit()
        activity.advance_segments("intro", finished)


async def analysis_target(db, row, file, rows):
    # Resolve once on dispatch, not on every activity socket heartbeat.
    series = aliased(MediaItem)
    query = (
        select(
            MediaItem.title,
            MediaItem.original_title,
            MediaItem.season_number,
            MediaItem.episode_number,
            series.title,
            series.original_title,
            MediaItem.id,
            series.id,
            MediaItem.parent_id,
        )
        .select_from(MediaItemFile)
        .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
        .outerjoin(series, series.id == MediaItem.series_id)
        .where(MediaItemFile.media_file_id == row.file_id, MediaItem.kind.in_(("movie", "episode")))
        .order_by(MediaItem.id)
        .limit(1)
    )
    item = (await db.execute(query)).first()
    fallback = Path(file.file_name).stem
    if not item:
        return activity.AnalysisTarget(file_id=row.file_id, title=fallback)
    title, original, season, episode, show, original_show, item_id, series_id, parent_id = item
    if episode is None:
        return activity.AnalysisTarget(file_id=row.file_id, item_id=item_id, title=title or original or fallback)
    episodes = (episode,)
    if row.kind == "intro":
        episodes = tuple(sorted({job.episode for job, _ in rows}))
    return activity.AnalysisTarget(
        file_id=row.file_id,
        item_id=series_id if row.kind == "intro" and series_id else item_id,
        season_id=parent_id if row.kind == "intro" and series_id else None,
        title=show or original_show or title or original or fallback,
        season=season,
        episodes=episodes,
        episode_title=(title or original or None) if len(episodes) == 1 and (show or original_show) else None,
    )


async def process(row: Analysis, file: MediaFile, cfg: AnalysisConfig, generation: int):
    async with async_session_maker() as db:
        settings = await db.get(DetectionSettings, 1)
        if not settings or settings.generation != generation or not same_version(row.version, stamp(file, row.kind)):
            return
        batch_rows = await group(db, row, cfg)
        if not any(
            j.file_id == row.file_id and j.version == row.version and j.state == "pending" for j, _ in batch_rows
        ):
            return
        target = await analysis_target(db, row, file, batch_rows)
    kind = "segment_intro" if row.kind == "intro" else "segment_credits"
    with activity.track(kind, target=target):
        return await process_group(batch_rows, row, cfg, generation)


async def process_group(batch_rows, row, cfg, generation):
    key = (row.file_id, row.kind)
    if any(job.check_chapter for job, _ in batch_rows):
        await audit_chapters(batch_rows, generation)
        return

    def snapshot(rows):
        return [
            (j.file_id, j.version, j.season, j.episode, j.priority, j.state, j.recovery_only, j.segments, f.file_path)
            for j, f in rows
        ]

    scheduler = get_transcoder().scheduler
    device = scheduler.reserve_background(row.kind) if cfg.acceleration != "cpu" else None
    active[key] = device.name if device else "CPU"
    start = monotonic()
    try:
        try:
            results = await analyze_batch(batch_rows, row, device, cfg)
        except (OSError, ValueError, RuntimeError, TimeoutError) as exc:
            log.warning("Segment detection failed for %s: %s", key, exc)
            message = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            results = {j.file_id: engine.Result([], message[:160]) for j, _ in batch_rows}
        elapsed = (monotonic() - start) / sum(
            j.state != "done" or (not j.segments and results[j.file_id].segments != []) for j, _ in batch_rows
        )
        async with async_session_maker() as db:
            settings = await db.get(DetectionSettings, 1)
            if not settings or settings.generation != generation:
                return
            current = await group(db, row, cfg)
            if snapshot(current) != snapshot(batch_rows):
                return
            for job, _ in current:
                result = results[job.file_id]
                if job.state == "done" and (
                    result.error or (job.kind == "intro" and (job.segments or not result.segments))
                ):
                    continue
                if job.priority == MANUAL:
                    job.priority = 1
                job.state = "error" if result.error else "done"
                job.error = result.error
                if not result.error:
                    job.segments = [part.model_dump() for part in result.segments]
                job.recovery_only = False
                job.fingerprint = None
                job.elapsed = elapsed
                job.device = active[key]
            await db.commit()
            activity.advance_segments(row.kind, sum(job.state == "pending" for job, _ in batch_rows))
            return next((job.error for job, _ in current if job.error), None)
    finally:
        scheduler.release_background(device)
        active.pop(key, None)


async def next_jobs(db: AsyncSession, cfg: AnalysisConfig, first: str = "intro", ready: set[str] | None = None):
    if not cfg.enabled:
        return []
    query = (
        select(Analysis, MediaFile)
        .join(MediaFile, MediaFile.id == Analysis.file_id)
        .where(Analysis.state == "pending", visible_analyses(cfg))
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
    # Alternate at equal priority, but always put new files ahead of the overnight backlog.
    candidates = []
    limit = min(video_budget.limit, cfg.workers)
    for kind in KINDS:
        version = INTRO_VERSION if kind == "intro" else CREDITS_VERSION
        candidates_query = query.where(Analysis.kind == kind, Analysis.version.startswith(f"{version}:"))
        if cfg.paused or kind in cfg.paused_kinds:
            candidates_query = candidates_query.where(Analysis.priority == MANUAL)
        seasons = set()
        count = 0
        # A manual request can sit behind a whole page of stale files while discovery is paused.
        # Bound memory, not the number of candidates checked against the current file stamp.
        result = await db.stream(candidates_query.execution_options(yield_per=64))
        try:
            async for row, file in result:
                if not same_version(row.version, stamp(file, row.kind)) or row.season in seasons:
                    continue
                if row.season and kind == "intro":
                    seasons.add(row.season)
                if ready is not None:
                    ready.add(kind)
                candidates.append((count, row, file))
                count += 1
                if count >= limit:
                    break
        finally:
            await result.close()
    candidates.sort(key=lambda c: (-c[1].priority, c[0], c[1].kind != first))
    return [(row, file) for _, row, file in candidates[:limit]]


def can_dispatch():
    return not (video_budget.playing or wake.is_set() or get_transcoder().scheduler.jobs)


def group_key(row):
    return row.kind, row.season if row.kind == "intro" and row.season else row.file_id


async def refill(pending, cfg):
    # A short credits job should not leave a GPU idle until a whole season finishes.
    # Never overlap two scans of one season, even when their first file differs.
    slots = await capacity(cfg) - video_budget.active
    if slots <= 0 or not can_dispatch():
        return []
    busy = {group_key(row) for row in pending}
    first = "credits" if any(row.kind == "intro" for row in pending) else "intro"
    async with async_session_maker() as db:
        rows = await next_jobs(db, cfg, first)
    return [(row, file) for row, file in rows if group_key(row) not in busy][:slots]


async def batch(jobs, cfg, generation, runs=None):
    tasks = {}
    pending = set()
    started = monotonic()

    def launch(rows):
        if runs is not None:
            start_runs(rows, runs)
        for row, file in rows:
            task = asyncio.create_task(process(row, file, cfg, generation))
            tasks[task] = row
            pending.add(task)
            video_budget.active += 1

    try:
        launch(jobs)
        while pending and not (video_budget.playing or get_transcoder().scheduler.jobs):
            for task in pending:
                if tasks[task].kind in interrupt and not task.cancelling():
                    task.cancel()
            done, pending = await asyncio.wait(pending, timeout=0.5, return_when=asyncio.FIRST_COMPLETED)
            video_budget.active -= len(done)
            if done:
                video_budget.changed.set()
            # Bound refills to let discovery, progress and settings refresh regularly.
            if (
                runs is not None
                and pending
                and done
                and can_dispatch()
                and monotonic() - started < 60
                and len(tasks) < 64
            ):
                rows = await refill([tasks[t] for t in pending], cfg)
                if can_dispatch():
                    launch(rows)
    finally:
        for task in tasks:
            if not task.done() and not task.cancelling():
                task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        video_budget.active -= len(pending)
        video_budget.changed.set()
    errors = {}
    for row, result in zip(tasks.values(), results, strict=True):
        kind = row.kind
        if isinstance(result, Exception):
            log.error("Analysis batch failed for %s", kind, exc_info=result)
            errors[kind] = type(result).__name__
            # Back off without dropping successful results or attributing a failure to the other task.
            await asyncio.sleep(1)
        if isinstance(result, str):
            errors[kind] = result
    return errors


def start_runs(jobs, runs):
    for kind in {row.kind for row, _ in jobs}:
        key = "segment_intro" if kind == "intro" else "segment_credits"
        if kind not in runs:
            label = "Intro detection" if kind == "intro" else "Credits detection"
            runs[kind] = start_background_run(key, f"activity.{key}", label)


async def run_batch(jobs, cfg, generation, runs):
    first = "credits" if jobs[0][0].kind == "intro" else "intro"
    start_runs(jobs, runs)
    errors = await batch(jobs, cfg, generation, runs)
    for kind, error in errors.items():
        runs[kind].error = error
    return first


async def monitor_segments():
    global audio_unavailable
    revision = -1
    sample_at = 0.0
    refresh = 0.0
    cfg = AnalysisConfig()
    runs: dict[str, JobExecutionRecord] = {}
    first = "intro"
    while True:
        try:
            if wake.is_set():
                refresh = sample_at = 0
                for kind in runs.keys() & interrupt:
                    finish_background_run(runs.pop(kind), interrupted=True)
                interrupt.clear()
                wake.clear()
            ready: set[str] = set()
            async with async_session_maker() as db:
                settings = await ensure_settings(db)
                cfg = AnalysisConfig.model_validate(settings.config)
                jobs = []
                if cfg.enabled and not video_budget.playing and not get_transcoder().scheduler.jobs:
                    automatic = not cfg.paused and not set(KINDS).issubset(cfg.paused_kinds)
                    if automatic and (
                        monotonic() >= refresh or (revision != activity.revision and monotonic() >= refresh - 270)
                    ):
                        audio_unavailable = not await engine.chromaprint_available()
                        revision = activity.revision
                        await discover(db, settings, cfg)
                        sample_at = 0
                        refresh = 0 if video_budget.playing else monotonic() + 300
                    if not video_budget.playing and video_budget.active == 0 and not wake.is_set():
                        jobs = await next_jobs(db, cfg, first, ready)
                        if jobs and monotonic() >= sample_at:
                            await sample_progress(db, cfg)
                            sample_at = monotonic() + 60
            if wake.is_set():
                continue
            for kind in runs.keys() - ready:
                stopped = not cfg.enabled or video_budget.playing or bool(get_transcoder().scheduler.jobs)
                finish_background_run(runs.pop(kind), interrupted=stopped)
            jobs = jobs[: await capacity(cfg)] if jobs else []
            if jobs and not video_budget.active and can_dispatch():
                first = await run_batch(jobs, cfg, settings.generation, runs)
                continue
        except asyncio.CancelledError:
            for run in runs.values():
                finish_background_run(run, interrupted=True)
            raise
        except Exception as exc:
            for run in runs.values():
                run.error = type(exc).__name__
                finish_background_run(run)
            runs.clear()
            log.exception("Media segment worker failed")
            refresh = 0
        with suppress(TimeoutError):
            await asyncio.wait_for(wake.wait(), 10 if cfg.enabled else 60)
