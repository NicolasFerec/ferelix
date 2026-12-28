"""Durable metadata processing: fetch outside SQL, then apply one atomic catalogue update."""

import asyncio
import hashlib
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from PIL import Image
from sqlalchemy import delete, false, func, or_, select, update

from app.database import async_session_maker
from app.models.library import Library
from app.models.media_file import MediaFile
from app.models.metadata import Artwork, EpisodeArtworkJob, MediaItem, MediaItemFile, MetadataJob
from app.services import activity
from app.services.catalogue import available_file_filter
from app.services.media_names import clean_release_name, parse_name, parse_series_name
from app.services.scan_workers import indexing, recent_items, video_budget

from .enrichment import _fetch
from .files import artwork_path, export_managed_nfo, metadata_directory, store_artwork
from .http import CachedHTTP, download, paced_download, utcnow
from .merge import _save_artwork, _save_children, _save_collection, _save_proposal
from .providers import TMDB
from .types import (
    IdentificationRequired,
    MatchCandidate,
    MetadataConflict,
    MetadataProposal,
    ProviderPaused,
    ProviderUnavailable,
)

logger = logging.getLogger(__name__)
_claim_lock = asyncio.Lock()
_write_lock = asyncio.Lock()
_active: set[int] = set()
_NETWORK_WORKERS = 4


_runtime_slots = asyncio.Semaphore(4)


async def _load_runtime(tmdb: TMDB, candidate: MatchCandidate, locale: str) -> None:
    try:
        async with _runtime_slots:
            data = await tmdb.get(f"movie/{candidate.provider_id}", language=locale)
    except ProviderUnavailable, OSError:
        return
    runtime = data.get("runtime")
    if str(data.get("id")) == candidate.provider_id and type(runtime) is int and runtime > 0:
        candidate.runtime = runtime


async def search_metadata(
    query: str, kind: str = "movie", locale: str = "fr-FR", provider: str = "tmdb", year: int | None = None
) -> list[MatchCandidate]:
    if kind not in {"movie", "series", "collection"} or not query.strip() or len(query) > 200:
        raise ValueError("Search requires a movie, series or collection title of at most 200 characters")
    if provider != "tmdb":
        raise ValueError("Unsupported metadata provider")
    tmdb = TMDB(CachedHTTP())
    results = await tmdb.search(query, kind, locale, year=year)
    if kind == "movie":
        # Only manual searches need durations for every result. Return partial
        # enrichment rather than holding the entire list during a provider outage.
        try:
            async with asyncio.timeout(2):
                await asyncio.gather(*(_load_runtime(tmdb, row, locale) for row in results if not row.runtime))
        except TimeoutError:
            pass
    return results


async def _one_artwork(
    source: str, path: Path | None, http: CachedHTTP | None, *, episode: bool = False
) -> tuple[str, str, str]:
    if source.startswith(("https://", "http://")):
        key = ("episode480:" if episode else "") + f"artwork:{hashlib.sha256(source.encode()).hexdigest()}"
        if (
            http
            and (cached := await http.cached(key))
            and await asyncio.to_thread(artwork_path(cached["path"]).is_file)
        ):
            return cached["path"], cached["sha256"], source
        content = await paced_download(download, source)
    elif path:
        directory = path if await asyncio.to_thread(path.is_dir) else path.parent
        candidate = (directory / source).resolve()
        if (
            not candidate.is_relative_to(directory.resolve())
            and not candidate.is_relative_to((metadata_directory() / "artwork").resolve())
        ) or candidate.stat().st_size > 20_000_000:
            raise ValueError("NFO artwork must be inside the media directory")
        content = await asyncio.to_thread(candidate.read_bytes)
        key = None
    else:
        raise ValueError("Local artwork has no associated media directory")
    location, digest = await asyncio.to_thread(store_artwork, content, episode)
    if http and key:
        await http.put(key, "artwork", {"path": location, "sha256": digest}, 30 * 86400)
    return location, digest, source


# Limit concurrent image decodes separately from library scans. Equal URLs
# share a lock so a second viewer reuses the first viewer's cached WebP.
_portrait_slots = asyncio.Semaphore(4)
_portrait_locks = [asyncio.Lock() for _ in range(32)]


async def load_portrait(source: str, session_factory: Any) -> tuple[Path, str]:
    async with _portrait_locks[hash(source) % len(_portrait_locks)], _portrait_slots:
        try:
            location, digest, _ = await _one_artwork(source, None, CachedHTTP(session_factory))
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise ProviderUnavailable("Portrait unavailable") from error
        return artwork_path(location), digest


async def _prepare_artwork(
    proposal: MetadataProposal, path: Path | None, http: CachedHTTP | None = None, *, defer_secondary: bool = False
) -> dict[str, tuple[str, str, str]]:
    path = proposal.artwork_base or path
    results: dict[str, tuple[str, str, str]] = {}

    async def prepare(role: str, source: str) -> None:
        episode = proposal.kind == "episode" and role == "backdrop"
        secondary = (proposal.kind == "season" and role == "poster") or (
            proposal.kind in ("series", "movie") and role == "backdrop"
        )
        if (episode or (secondary and defer_secondary)) and source.startswith(("https://", "http://")):
            proposal.deferred_role = role
            proposal.deferred_still = source
            return
        try:
            results[role] = await _one_artwork(source, path, http, episode=episode)
        except (ProviderUnavailable, ValueError, OSError, SyntaxError, Image.DecompressionBombError) as error:
            if isinstance(error, ProviderPaused):
                proposal.artwork_retry_at = max(proposal.artwork_retry_at or error.retry_at, error.retry_at)
            proposal.artwork_errors.append(f"{role}: {error}")

    if proposal.artwork:
        async with asyncio.TaskGroup() as group:
            for role, source in proposal.artwork.items():
                group.create_task(prepare(role, source))
    proposal.prepared_artwork = results
    children = proposal.children + ([proposal.collection] if proposal.collection else [])
    for child in children:
        if proposal.kind == "collection" and child.artwork_base is None:
            continue
        await _prepare_artwork(child, path, http, defer_secondary=defer_secondary)
        proposal.artwork_errors.extend(child.artwork_errors)
        if child.artwork_retry_at:
            proposal.artwork_retry_at = max(proposal.artwork_retry_at or child.artwork_retry_at, child.artwork_retry_at)
    return results


@dataclass
class ClaimedMetadata:
    id: int
    item: MediaItem
    source: MediaItem
    library: Library | None
    path: Path | None
    child_files: dict[tuple[int, int], Path]
    absolute_numbers: list[int]
    mode: str
    recursive: bool | None
    manual: bool = False
    duration: float | None = None
    episode_durations: dict[tuple[int, int], float] | None = None
    pending_episodes: bool = False


_WAIT_FOR_EPISODES = "Waiting for episode durations"


async def _next_job(session, pending, expired) -> MetadataJob | None:
    # Compare just the two queue heads. OR + ORDER BY sorts the entire backlog on SQLite.
    order = (MetadataJob.manual.desc(), MetadataJob.next_attempt_at, MetadataJob.id)
    head = select(MetadataJob.id).order_by(*order).limit(1).correlate(None)
    # A movie's duration may disambiguate otherwise identical matches.
    waiting = (
        select(MediaItemFile.item_id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            MediaItemFile.item_id == MetadataJob.item_id,
            MediaFile.pending_probe.is_not(None),
            available_file_filter(),
        )
        .correlate(MetadataJob)
        .exists()
    )
    head = head.where(or_(MetadataJob.manual, MetadataJob.mode == "export", ~waiting))
    # First attempts can match immediately on the title and year. If that
    # fails during a bulk import, wait for the remaining runtimes before retrying.
    waiting_episodes = (
        select(MediaItem.id)
        .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            MediaItem.series_id == MetadataJob.item_id, MediaFile.pending_probe.is_not(None), available_file_filter()
        )
        .correlate(MetadataJob)
        .exists()
    )
    head = head.where(or_(MetadataJob.error.is_(None), MetadataJob.error != _WAIT_FOR_EPISODES, ~waiting_episodes))
    priority = recent_items()
    if video_budget.playing:
        head = head.where(MetadataJob.manual)
    elif indexing:
        head = head.where(MetadataJob.manual | MetadataJob.item_id.in_(priority))
    if _active:
        # A movie can also merge its entire collection. Reserve the shared root.
        busy = select(MediaItem.id).where(
            or_(MediaItem.id.in_(_active), MediaItem.series_id.in_(_active), MediaItem.collection_id.in_(_active))
        )
        head = head.where(MetadataJob.item_id.not_in(busy))
    candidates = [head.where(condition).scalar_subquery() for condition in (pending, expired)]
    if priority:
        candidates.extend(
            head.where(condition, MetadataJob.item_id.in_(priority)).scalar_subquery()
            for condition in (pending, expired)
        )
        order = (
            MetadataJob.manual.desc(),
            MetadataJob.item_id.in_(priority).desc(),
            MetadataJob.next_attempt_at,
            MetadataJob.id,
        )
    return await session.scalar(select(MetadataJob).where(MetadataJob.id.in_(candidates)).order_by(*order).limit(1))


async def _claim(session_factory: Any) -> ClaimedMetadata | None:
    async with session_factory() as session:
        now = utcnow()
        pending = (MetadataJob.status == "pending") & (MetadataJob.next_attempt_at <= now)
        expired = (MetadataJob.status == "running") & (MetadataJob.lease_until < now)
        eligible = or_(pending, expired)
        job = await _next_job(session, pending, expired)
        # Sample once per queue, not per worker or connected dashboard.
        if job is None and not _active:
            for key in ("metadata", "export"):
                activity.queues[key].observe(0)
        elif job is not None and activity.queues["export" if job.mode == "export" else "metadata"].needs_sample(1):
            rows = await session.execute(
                select(MetadataJob.mode, func.count())
                .where(or_(pending, MetadataJob.status == "running"))
                .group_by(MetadataJob.mode)
            )
            totals = Counter(dict(rows.all()))
            activity.queues["export"].observe(totals["export"])
            activity.queues["metadata"].observe(totals.total() - totals["export"])
        if job is None:
            await session.commit()
            return None
        claimed = await session.execute(
            update(MetadataJob)
            .where(MetadataJob.id == job.id, eligible)
            .values(status="running", attempts=MetadataJob.attempts + 1, lease_until=now + timedelta(minutes=5))
            .execution_options(synchronize_session=False)
        )
        if claimed.rowcount != 1:
            await session.rollback()
            return None
        item = await session.get(MediaItem, job.item_id)
        if item is None or item.generation != job.generation:
            job.status = "cancelled"
            await session.commit()
            activity.manual_cancelled(job.item_id, job.id)
            return None
        source = item
        if job.mode != "export" and item.kind in {"season", "episode"} and item.series_id is not None:
            series = await session.get(MediaItem, item.series_id)
            if series is None:
                job.status, job.error = "failed", "Containing series is unavailable"
                await session.commit()
                activity.manual_cancelled(job.item_id, job.id)
                return None
            source = series
        library = await session.get(Library, item.metadata_library_id) if item.metadata_library_id else None
        file = await session.scalar(
            select(MediaFile)
            .join(MediaItemFile, MediaItemFile.media_file_id == MediaFile.id)
            .where(MediaItemFile.item_id == source.id, MediaFile.deleted_at.is_(None))
            .order_by(MediaItemFile.position, MediaFile.id)
            .limit(1)
        )
        path = Path(file.file_path) if file else None
        if path is None and source.kind == "series":
            raw_path = (source.provider_data or {}).get("directory")
            path = Path(raw_path) if raw_path else None
        child_files = {}
        episode_durations = {}
        pending_episodes = False
        absolute_numbers = []
        if source.kind == "series":
            rows = await session.execute(
                select(
                    MediaItem, MediaFile.file_path, MediaFile.duration, MediaFile.pending_probe, MediaFile.scan_error
                )
                .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
                .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
                .where(
                    MediaItem.series_id == source.id, MediaFile.deleted_at.is_(None), MediaFile.trailer_for.is_(None)
                )
                .order_by(MediaFile.id)
            )
            # A combined episode file has one duration for the whole range.
            links: Counter[Path] = Counter()
            for child, file_path, seconds, pending_probe, scan_error in rows:
                links[Path(file_path)] += 1
                if child.season_number is not None and child.episode_number is not None:
                    coordinate = (child.season_number, child.episode_number)
                    child_files[coordinate] = Path(file_path)
                    pending_episodes |= pending_probe is not None
                    episode_durations.pop(coordinate, None)
                    if seconds and not pending_probe and not scan_error:
                        episode_durations[coordinate] = seconds
                elif child.parent_id == source.id and child.episode_number is not None and child.order_confirmed:
                    absolute_numbers.append(child.episode_number)
            episode_durations = {
                key: seconds for key, seconds in episode_durations.items() if links[child_files[key]] == 1
            }
        await session.commit()
        return ClaimedMetadata(
            job.id,
            item,
            source,
            library,
            path,
            child_files,
            absolute_numbers,
            job.mode,
            job.recursive,
            job.manual,
            file.duration if file else None,
            episode_durations,
            pending_episodes,
        )


async def process_metadata_jobs(
    limit: int = 1, session_factory: Any = async_session_maker, http: CachedHTTP | None = None
) -> int:
    """Process bounded durable jobs; safe to schedule repeatedly in the single API worker."""
    completed = 0
    for _ in range(min(max(limit, 0), 10)):
        async with _claim_lock:
            if len(_active) >= _NETWORK_WORKERS:
                break
            async with _write_lock:
                claimed = await _claim(session_factory)
            if not claimed:
                break
            scope = claimed.item.series_id or claimed.item.collection_id or claimed.item.id
            _active.add(scope)
        try:
            with activity.track(
                "export" if claimed.mode == "export" else "metadata",
                queue="export" if claimed.mode == "export" else "metadata",
                item_id=claimed.item.id,
                manual_job=claimed.id if claimed.manual and claimed.mode != "export" else None,
            ):
                completed += await _process_claim(claimed, session_factory, http)
        finally:
            _active.discard(scope)
    return completed


async def _process_claim(claimed: ClaimedMetadata, session_factory: Any, http: CachedHTTP | None) -> int:
    client = http or CachedHTTP(session_factory, fresh=claimed.manual)
    job_id, item, library = claimed.id, claimed.item, claimed.library
    try:
        if claimed.mode == "export":
            await _finish_export(job_id, item, session_factory, recursive=claimed.recursive is not False)
            return 1
        async with asyncio.timeout(120):
            proposal = await _fetch_claimed(claimed, client, session_factory)
            proposal.artwork = {
                role: source
                for role, source in proposal.artwork.items()
                if not item.locked and role not in (item.locked_fields or [])
            }
        try:
            async with asyncio.timeout(60):
                assets = await _prepare_artwork(
                    proposal,
                    claimed.path,
                    client,
                    defer_secondary=not claimed.manual and bool(indexing or activity.queues["probe"].remaining),
                )
        except TimeoutError:
            proposal.artwork_errors.append("Artwork download deadline reached; remaining images will retry")
            assets = proposal.prepared_artwork
        async with _write_lock:
            await _apply_downloaded(session_factory, job_id, item, library, proposal, assets, source=claimed.source)
        if library and library.metadata_export_nfo and not proposal.issue:
            if proposal.artwork_errors:
                await export_metadata_nfo(item.id, session_factory, recursive=claimed.recursive is not False)
            else:
                await _finish_export(job_id, item, session_factory, recursive=claimed.recursive is not False)
        return int(not proposal.artwork_errors)
    except (
        ProviderUnavailable,
        IdentificationRequired,
        MetadataConflict,
        ValueError,
        OSError,
        TimeoutError,
    ) as error:
        await _record_failure(session_factory, job_id, item, error, pending_episodes=claimed.pending_episodes)
    except Exception as error:
        logger.exception("Unexpected metadata processing failure for job %s", job_id)
        await _record_failure(session_factory, job_id, item, error)
    return 0


async def _fetch_collection_members(
    collection: MetadataProposal, item: MediaItem, library: Library | None, http: CachedHTTP, session_factory: Any
) -> list[MetadataProposal]:
    identifiers = [child.fields["provider_ids"]["tmdb"] for child in collection.children]
    if not identifiers:
        return []
    local_movies: dict[str, tuple[MediaItem, Path]] = {}
    async with session_factory() as session:
        rows = await session.execute(
            select(MediaItem, MediaFile.file_path)
            .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
            .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
            .where(
                MediaItem.kind == "movie",
                MediaItem.metadata_library_id == item.metadata_library_id,
                MediaItem.provider_ids["tmdb"].as_string().in_(identifiers),
                MediaFile.deleted_at.is_(None),
            )
            .order_by(MediaItem.id, MediaItemFile.position, MediaFile.id)
        )
        for movie, file_path in rows:
            local_movies.setdefault(movie.provider_ids["tmdb"], (movie, Path(file_path)))
    members = []
    for identifier, summary in zip(identifiers, collection.children, strict=True):
        if identifier in local_movies:
            movie, path = local_movies[identifier]
            member = await _fetch(movie, library, path, http, include_collection=False)
            member.artwork_base = path
            provider_ids = member.fields.setdefault("provider_ids", {})
            if provider_ids.setdefault("tmdb", identifier) != identifier:
                raise IdentificationRequired("Local NFO identity conflicts with the collection member")
        else:
            member = summary
        members.append(member)
    return members


async def _fetch_claimed(claimed: ClaimedMetadata, http: CachedHTTP, session_factory: Any) -> MetadataProposal:
    item, source = claimed.item, claimed.source
    if (source.provider_data or {}).get("detached"):
        raise IdentificationRequired("Choose a new association before refreshing")
    if item.locked and (item.kind not in {"series", "season", "collection"} or claimed.recursive is False):
        return MetadataProposal(item.kind)
    proposal = await _fetch(
        source,
        claimed.library,
        claimed.path,
        http,
        claimed.child_files,
        claimed.absolute_numbers,
        claimed.duration,
        claimed.episode_durations,
    )
    if item.id != source.id:
        seasons = (
            [proposal]
            if item.kind == "episode" and item.season_number is None
            else [child for child in proposal.children if child.fields.get("season_number") == item.season_number]
        )
        if len(seasons) != 1:
            raise IdentificationRequired("Provider did not return this season")
        if item.kind == "season":
            proposal = seasons[0]
        else:
            episodes = [
                child
                for child in seasons[0].children
                if child.kind == "episode" and child.fields.get("episode_number") == item.episode_number
            ]
            if len(episodes) != 1:
                raise IdentificationRequired("Provider did not return this episode")
            proposal = episodes[0]
        previous = item.provider_ids or {}
        if any(
            previous[key] != value for key, value in proposal.fields.get("provider_ids", {}).items() if key in previous
        ):
            raise IdentificationRequired("The provider identity conflicts with the selected item")
    if claimed.recursive is True and item.kind == "collection":
        proposal.children = await _fetch_collection_members(proposal, item, claimed.library, http, session_factory)
    if claimed.recursive is False:
        proposal.children = []
        proposal.collection = None
        if item.kind in {"series", "season", "collection"}:
            proposal.hierarchy_complete = False
            proposal.order_confirmed = False
    return proposal


async def _apply_downloaded(
    session_factory: Any,
    job_id: int,
    item: MediaItem,
    library: Library | None,
    proposal: MetadataProposal,
    assets: dict[str, tuple[str, str, str]],
    *,
    source: MediaItem,
) -> None:
    async with session_factory() as session:
        current = await session.get(MediaItem, item.id)
        if current is None or current.revision != item.revision or current.generation != item.generation:
            raise MetadataConflict("Item changed while metadata was downloading")
        if source.id != item.id:
            series = await session.get(MediaItem, source.id, with_for_update=True)
            if series is None or series.revision != source.revision or series.generation != source.generation:
                raise MetadataConflict("Containing series changed while metadata was downloading")
        job = await session.get(MetadataJob, job_id)
        mode = getattr(job, "mode", "unlocked")
        manual = bool(job and job.manual)
        await _save_proposal(session, current, proposal, item.generation, item.revision, mode, manual=manual)
        if current.locked:
            current.metadata_status = "ready"
        if proposal.children or (proposal.hierarchy_complete and current.kind in ("season", "collection")):
            if current.kind == "collection":
                await _save_collection(session, current, proposal, mode, refresh_members=bool(job and job.recursive))
            else:
                await _save_children(
                    session,
                    current,
                    proposal,
                    current.series_id or current.id,
                    mode,
                    manual=manual,
                )
        if "collections" not in current.locked_fields and proposal.collection:
            await _save_collection(session, current, proposal.collection, mode)
        await _save_artwork(session, current, assets, mode)
        if job:
            job.status, job.error, job.lease_until = "done", None, None
            if proposal.artwork_retry_at:
                _postpone(job, ProviderPaused(proposal.artwork_retry_at))
                current.metadata_status = "partial"
            elif proposal.artwork_errors:
                job.status = "pending" if job.attempts < 5 else "failed"
                job.error = "; ".join(proposal.artwork_errors)[:500]
                job.next_attempt_at = utcnow() + timedelta(seconds=min(3600, 60 * 2 ** min(job.attempts, 6)))
                current.metadata_status = "partial"
            elif proposal.issue:
                job.status, job.error = (
                    "needs_identification",
                    "Series identified but episode numbering requires review",
                )
            elif library and library.metadata_export_nfo:
                job.mode, job.status = "export", "pending"
            if proposal.issue:
                current.metadata_status = "needs_identification"
        await session.commit()


async def _finish_export(job_id: int, snapshot: MediaItem, session_factory: Any, *, recursive: bool = True) -> None:
    async with asyncio.timeout(60):
        await export_metadata_nfo(snapshot.id, session_factory, recursive=recursive)
    async with session_factory() as session:
        job = await session.get(MetadataJob, job_id)
        current = await session.get(MediaItem, snapshot.id)
        if job:
            job.status = "done" if current and current.generation == snapshot.generation else "cancelled"
            job.error, job.lease_until = None, None
            await session.commit()


async def export_metadata_nfo(
    item_id: int, session_factory: Any = async_session_maker, *, recursive: bool = True
) -> int:
    """Export configured local sidecars, including child episodes, without a database write transaction."""
    writes: list[tuple[MediaItem, Path]] = []
    images: dict[int, dict[str, str]] = {}
    async with session_factory() as session:
        item = await session.get(MediaItem, item_id)
        if item is None or not item.metadata_library_id:
            return 0
        library = await session.get(Library, item.metadata_library_id)
        if library is None or not library.metadata_export_nfo:
            return 0
        nodes = list(
            await session.scalars(
                select(MediaItem).where(
                    or_(
                        MediaItem.id == item_id,
                        MediaItem.series_id == item_id,
                        MediaItem.parent_id == item_id,
                        MediaItem.collection_id == item_id if item.kind == "collection" and recursive else false(),
                    )
                )
            )
        )
        for image in await session.scalars(select(Artwork).where(Artwork.item_id.in_([node.id for node in nodes]))):
            images.setdefault(image.item_id, {})[image.role] = str(artwork_path(image.path))
        link_count = (
            select(func.count())
            .select_from(MediaItemFile)
            .where(MediaItemFile.media_file_id == MediaFile.id)
            .correlate(MediaFile)
            .scalar_subquery()
        )
        files = (
            await session.execute(
                select(MediaItemFile.item_id, MediaFile.file_path, link_count)
                .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
                .where(MediaItemFile.item_id.in_([node.id for node in nodes]), MediaFile.deleted_at.is_(None))
                .order_by(MediaItemFile.position, MediaFile.id)
            )
        ).all()
        nodes_by_id = {node.id: node for node in nodes}
        paths: dict[int, Path] = {}
        for node_id, file_path, count in files:
            paths.setdefault(node_id, Path(file_path))
            if count == 1:
                node = nodes_by_id[node_id]
                if node.kind in {"movie", "episode"}:
                    writes.append((node, Path(file_path).with_suffix(".nfo")))
        for node in nodes:
            if node.kind == "series" and (node.provider_data or {}).get("directory"):
                writes.append((node, Path(node.provider_data["directory"]) / "tvshow.nfo"))
            elif node.kind == "season":
                episode = next((child for child in nodes if child.parent_id == node.id and child.id in paths), None)
                if episode:
                    writes.append((node, paths[episode.id].parent / "season.nfo"))
    counts = Counter(path for _, path in writes)
    unique_writes = [(node, path) for node, path in writes if counts[path] == 1]
    written = 0
    for node, path in unique_writes:
        if recursive or node.id == item_id:
            written += await asyncio.to_thread(export_managed_nfo, node, path, images.get(node.id))
    return written


def _postpone(job: MetadataJob, pause: ProviderPaused) -> None:
    job.status = "pending"
    job.attempts = max(0, job.attempts - 1)
    job.next_attempt_at = pause.retry_at
    job.lease_until = None
    job.error = str(pause)


def _diagnose(item: MediaItem, reason: str) -> None:
    data = item.provider_data or {}
    codes = {
        "No result for the series title and year": "year",
        "No result for the series title": "noResults",
        "No confirmed series for this country": "country",
        "Insufficient series evidence": "evidence",
        "No matching title and release year": "year",
        "No unique title, release year and runtime": "runtime",
    }
    code = codes.get(reason, "unconfirmed")
    if "numbering" in reason or "season" in reason or "episode" in reason:
        code = "numbering" if item.provider_ids else "structure"
    elif "identifier" in reason or "identit" in reason or "TVDB" in reason:
        code = "external"
    elif "Multiple" in reason or "ambiguous" in reason or "Both the full" in reason:
        code = "ambiguous"
    item.provider_data = {**data, "match_issue": code}
    # Only repair the exact default produced by the pre-region parser.
    if (
        item.kind != "series"
        or item.provider_ids
        or item.locked
        or "title" in (item.locked_fields or [])
        or (item.provenance or {}).get("title")
        or data.get("detached")
    ):
        return
    source = clean_release_name(Path(data.get("directory") or "").name)
    legacy = parse_name(source)[0]
    recovered = parse_series_name(source)[0]
    if (
        legacy == item.title == (data.get("discovery") or {}).get("title")
        and recovered != legacy
        and recovered.endswith(")")
    ):
        item.title = recovered
        item.revision += 1


async def _record_failure(
    session_factory: Any, job_id: int, snapshot: MediaItem, error: Exception, *, pending_episodes: bool = False
) -> None:
    async with session_factory() as session:
        job = await session.get(MetadataJob, job_id)
        item = await session.get(MediaItem, snapshot.id)
        if not job:
            return
        # On first import the common collection may only become known after
        # both downloads started. Retry under its scope, unless superseded.
        if (
            isinstance(error, MetadataConflict)
            and item is not None
            and item.kind == "movie"
            and item.generation == snapshot.generation
            and snapshot.collection_id is None
            and item.collection_id is not None
        ):
            job.status, job.next_attempt_at, job.lease_until = "pending", utcnow(), None
            job.attempts = max(0, job.attempts - 1)
            await session.commit()
            return
        stale = isinstance(error, MetadataConflict) or item is None or item.generation != snapshot.generation
        if not stale and isinstance(error, ProviderPaused):
            _postpone(job, error)
            await session.commit()
            return
        needs_match = isinstance(error, IdentificationRequired)
        if (
            needs_match
            and pending_episodes
            and not stale
            and not job.manual
            and snapshot.kind == "series"
            and job.error != _WAIT_FOR_EPISODES
        ):
            job.status, job.error, job.next_attempt_at, job.lease_until = "pending", _WAIT_FOR_EPISODES, utcnow(), None
            job.attempts = max(0, job.attempts - 1)
            await session.commit()
            return
        job.status = (
            "cancelled"
            if stale
            else "needs_identification"
            if needs_match
            else "pending"
            if job.attempts < 5
            else "failed"
        )
        job.error = str(error)[:500]
        job.lease_until = None
        job.next_attempt_at = utcnow() + timedelta(seconds=min(3600, 60 * 2 ** min(job.attempts, 6)))
        if item and not stale and job.mode != "export":
            if needs_match:
                _diagnose(item, str(error))
            item.metadata_status = "needs_identification" if needs_match else "error"
            if item.kind == "series":
                item.hierarchy_complete = False
        await session.commit()
        logger.info(
            "Metadata job %s (%s id=%s, status=%s): %s", job_id, snapshot.kind, snapshot.id, job.status, job.error
        )


def _same_image_job(job: EpisodeArtworkJob):
    return (
        EpisodeArtworkJob.item_id == job.item_id,
        EpisodeArtworkJob.generation == job.generation,
        EpisodeArtworkJob.revision == job.revision,
        EpisodeArtworkJob.source == job.source,
        EpisodeArtworkJob.role == job.role,
        EpisodeArtworkJob.mode == job.mode,
    )


async def _export_episode_image(job: EpisodeArtworkJob, session_factory: Any) -> None:
    # Keep the export durable across cancellation and restart. Never delete a replacement job.
    async with session_factory() as session:
        current = await session.scalar(
            select(MediaItem.id).where(
                MediaItem.id == job.item_id, MediaItem.generation == job.generation, MediaItem.revision == job.revision
            )
        )
    async with session_factory() as session:
        try:
            if current is not None:
                async with asyncio.timeout(60):
                    await export_metadata_nfo(job.item_id, session_factory, recursive=False)
        except (OSError, ValueError) as error:
            logger.warning("Cannot export episode NFO %s: %s", job.item_id, error)
            await session.execute(
                update(EpisodeArtworkJob)
                .where(*_same_image_job(job))
                .values(
                    attempts=job.attempts + 1,
                    next_attempt_at=utcnow() + timedelta(seconds=min(3600, 60 * 2 ** min(job.attempts, 6))),
                )
            )
        else:
            await session.execute(delete(EpisodeArtworkJob).where(*_same_image_job(job)))
        await session.commit()


async def _episode_image(job: EpisodeArtworkJob, session_factory: Any) -> None:
    if job.mode == "export":
        await _export_episode_image(job, session_factory)
        return
    pause = None
    try:
        asset = await _one_artwork(job.source, None, CachedHTTP(session_factory), episode=job.episode)
    except ProviderPaused as exc:
        asset, pause = None, exc
    except (ProviderUnavailable, ValueError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        asset = None
        logger.warning("Cannot fetch episode image %s: %s", job.item_id, exc)
    async with session_factory() as session:
        # Claim only after network I/O. A newer refresh may have replaced this request.
        owned = await session.scalar(
            update(EpisodeArtworkJob)
            .where(*_same_image_job(job))
            .values(attempts=EpisodeArtworkJob.attempts + 1)
            .returning(EpisodeArtworkJob)
        )
        if owned is None:
            return
        item = await session.get(MediaItem, job.item_id, with_for_update=True)
        if (
            not item
            or item.revision != job.revision
            or item.generation != job.generation
            or item.locked
            or job.role in item.locked_fields
        ):
            await session.delete(owned)
        elif asset:
            await _save_artwork(session, item, {job.role: asset}, job.mode)
            if await session.scalar(select(Library.metadata_export_nfo).where(Library.id == item.metadata_library_id)):
                # Commit the image and the remaining NFO work together.
                owned.mode, owned.attempts, owned.next_attempt_at = "export", 0, utcnow()
            else:
                await session.delete(owned)
        elif pause:
            owned.attempts = job.attempts
            owned.next_attempt_at = pause.retry_at
        elif owned.attempts < 5:
            owned.next_attempt_at = utcnow() + timedelta(seconds=60 * 2**job.attempts)
        else:
            await session.delete(owned)
        await session.commit()


async def process_episode_images(session_factory: Any = async_session_maker) -> int:
    """Independent, bounded single-consumer queue. Unfinished downloads stay durable."""
    async with session_factory() as session:
        queue = select(EpisodeArtworkJob).where(EpisodeArtworkJob.next_attempt_at <= utcnow())
        # Keep manual work and the open show responsive during a long import.
        if video_budget.playing:
            queue = queue.where(EpisodeArtworkJob.manual)
        elif indexing or activity.queues["probe"].remaining:
            priority = recent_items()
            selected = select(MediaItem.id).where(MediaItem.id.in_(priority) | MediaItem.series_id.in_(priority))
            queue = queue.where(EpisodeArtworkJob.manual | EpisodeArtworkJob.item_id.in_(selected))
        jobs = list(
            await session.scalars(
                queue.order_by(
                    EpisodeArtworkJob.manual.desc(), EpisodeArtworkJob.next_attempt_at, EpisodeArtworkJob.item_id
                ).limit(3)
            )
        )

        if len(jobs) < 3 or any(
            activity.queues["episode_export" if job.mode == "export" else "artwork"].needs_sample(1) for job in jobs
        ):
            counts = Counter(job.mode for job in jobs)
            if len(jobs) == 3:
                rows = await session.execute(
                    select(EpisodeArtworkJob.mode, func.count())
                    .where(EpisodeArtworkJob.next_attempt_at <= utcnow())
                    .group_by(EpisodeArtworkJob.mode)
                )
                counts = Counter(dict(rows.all()))
            activity.queues["episode_export"].observe(counts["export"])
            activity.queues["artwork"].observe(counts.total() - counts["export"])

    async def download_still(job: EpisodeArtworkJob) -> None:
        with activity.track(
            "export" if job.mode == "export" else "artwork",
            item_id=job.item_id,
            queue="episode_export" if job.mode == "export" else "artwork",
        ):
            await _episode_image(job, session_factory)

    async with asyncio.TaskGroup() as group:
        for job in jobs:
            group.create_task(download_still(job))
    return len(jobs)
