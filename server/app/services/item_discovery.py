"""Incrementally attach physical files to local editorial identities, without networking."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.database import async_session_maker
from app.models import Library, MediaFile, MediaItem, MediaItemFile, MediaView, MetadataJob, UserItemState
from app.services import activity
from app.services.library_paths import library_file_filter
from app.services.media_names import EPISODES, absolute_episode, anime_name, movie_name, parse_name
from app.services.metadata import enqueue_metadata

_discovery_lock = asyncio.Lock()


@dataclass
class _DiscoveryBatch:
    files: list[MediaFile]
    views: dict[int, list[MediaView]] = field(default_factory=lambda: defaultdict(list))
    series: dict[tuple, MediaItem] = field(default_factory=dict)
    children: dict[tuple[int, str], dict[tuple, list[MediaItem]]] = field(default_factory=dict)

    movie_titles: set[str] | None = None

    async def unseen_movie(self, session: AsyncSession, title: str) -> bool:
        # Only skip identity resolution when the existing SQL predicate cannot match.
        if self.movie_titles is None:
            names = {
                parse_name(name)[0].lower()
                for f in self.files
                for name in (Path(f.file_path).stem, anime_name(Path(f.file_path).stem))
            }
            fields = (
                func.lower(MediaItem.title),
                func.lower(MediaItem.original_title),
                func.lower(MediaItem.provider_data["discovery"]["title"].as_string()),
            )
            rows = await session.execute(
                select(*fields).where(MediaItem.kind == "movie", or_(*(field.in_(names) for field in fields)))
            )
            self.movie_titles = {name for row in rows for name in row if name}
        fresh = title.lower() not in self.movie_titles
        self.movie_titles.add(title.lower())
        return fresh

    async def siblings(self, session: AsyncSession, parent: MediaItem, kind: str) -> dict[tuple, list[MediaItem]]:
        key = (parent.id, kind)
        if key not in self.children:
            index: dict[tuple, list[MediaItem]] = defaultdict(list)
            for child in await session.scalars(
                select(MediaItem).where(
                    MediaItem.parent_id == parent.id,
                    MediaItem.kind == kind,
                    MediaItem.metadata_library_id == parent.metadata_library_id,
                )
            ):
                index[child.season_number, child.episode_number].append(child)
            self.children[key] = index
        return self.children[key]


async def _local_item(
    session: AsyncSession,
    library: Library,
    kind: str,
    title: str,
    *,
    batch: _DiscoveryBatch | None = None,
    parent: MediaItem | None = None,
    series: MediaItem | None = None,
    season: int | None = None,
    episode: int | None = None,
    year: int | None = None,
    available: datetime | None = None,
    provider_ids: dict[str, str] | None = None,
) -> tuple[MediaItem, bool]:
    siblings = None
    if batch and parent:
        siblings = await batch.siblings(session, parent, kind)
        matches = siblings[season, episode]
        if len(matches) == 1:
            return matches[0], False
    query = select(MediaItem).where(MediaItem.metadata_library_id == library.id, MediaItem.kind == kind)
    if kind in ("season", "episode"):
        query = query.where(
            MediaItem.parent_id == (parent.id if parent else None),
            MediaItem.season_number == season,
            MediaItem.episode_number == episode,
        )
    else:
        title_match = (
            (func.lower(MediaItem.title) == title.lower())
            | (func.lower(MediaItem.original_title) == title.lower())
            | (func.lower(MediaItem.provider_data["discovery"]["title"].as_string()) == title.lower())
        )
        if year:
            title_match = and_(
                title_match,
                (MediaItem.provider_data["discovery"]["year"].as_integer() == year)
                | (func.extract("year", MediaItem.release_date) == year),
            )
        if provider_ids:
            matches = []
            conflicts = []
            for provider, identifier in provider_ids.items():
                current = MediaItem.provider_ids[provider].as_string()
                matches.append(current == identifier)
                conflicts.append(and_(current.is_not(None), current != identifier))
            query = query.where(~or_(*conflicts))
            exact = list(await session.scalars(query.where(or_(*matches)).limit(2)))
            if len(exact) == 1:
                return exact[0], False
        query = query.where(title_match)
    if siblings is not None:
        candidates = siblings[season, episode]
    elif batch and kind == "movie" and await batch.unseen_movie(session, title) and not provider_ids:
        candidates = []
    else:
        candidates = list(await session.scalars(query.order_by(MediaItem.id).limit(2)))
    existing = candidates[0] if len(candidates) == 1 else None
    if existing:
        if provider_ids and "provider_ids" not in existing.locked_fields and not existing.locked:
            combined = {**existing.provider_ids, **provider_ids}
            if combined != existing.provider_ids:
                existing.provider_ids = combined
                await enqueue_metadata(session, existing, force=True)
        return existing, False
    item = MediaItem(
        kind=kind,
        title=title,
        first_available_at=available,
        metadata_library_id=library.id,
        metadata_locale=library.metadata_locale,
        parent_id=parent.id if parent else None,
        series_id=series.id if series else None,
        season_number=season,
        episode_number=episode,
        provider_ids=provider_ids or {},
        provider_data={"year": year, "discovery": {"year": year, "title": title}},
    )
    session.add(item)
    await session.flush()
    if siblings is not None:
        siblings[season, episode].append(item)
    return item, True


async def attach_file(  # ruff: ignore[complex-structure]
    session: AsyncSession,
    file: MediaFile,
    libraries: list[Library],
    *,
    batch: _DiscoveryBatch | None = None,
    reclassify: MediaItem | None = None,
) -> list[MediaItem]:
    if file.trailer_for is not None:
        return []
    existing_ids = (
        []
        if batch
        else list(await session.scalars(select(MediaItemFile.item_id).where(MediaItemFile.media_file_id == file.id)))
    )
    if existing_ids:
        return list(await session.scalars(select(MediaItem).where(MediaItem.id.in_(existing_ids))))
    owners = [library for library in libraries if file.file_path.startswith(library.path.rstrip("/") + "/")]
    if not owners:
        return []
    library = max(owners, key=lambda entry: len(entry.path.rstrip("/")))
    path = Path(file.file_path)
    match = EPISODES.search(path.stem)
    if match and match[3] and not 0 <= int(match[3]) - int(match[2]) <= 20:
        # Keep ambiguous ranges in the catalogue for manual association instead
        # of repeatedly starving the durable backlog with the same invalid file.
        match = None
    available = file.created_at if file.deleted_at is None else None
    items: list[MediaItem] = []
    is_tv_library = library.library_type in {"show", "tv_show"}

    async def find_series(title: str, year: int | None, identifiers: dict[str, str]) -> tuple[MediaItem, bool]:
        key = (library.id, title, year, tuple(sorted(identifiers.items())))
        if batch and key in batch.series:
            return batch.series[key], False
        result, created = await _local_item(session, library, "series", title, year=year, provider_ids=identifiers)
        if batch:
            batch.series[key] = result
        return result, created

    if reclassify is not None and (not is_tv_library or not match or match[3] or len(EPISODES.findall(path.stem)) != 1):
        return []
    if is_tv_library and match:
        relative = path.relative_to(Path(library.path))
        series_name = relative.parts[0] if len(relative.parts) > 1 else path.stem[: match.start()]
        title, year, identifiers = parse_name(
            anime_name(series_name) if library.metadata_profile == "anime" else series_name
        )
        series, new = await find_series(title, year, identifiers)
        if new:
            directory = Path(library.path) / relative.parts[0] if len(relative.parts) > 1 else Path(library.path)
            series.provider_data = {**series.provider_data, "directory": str(directory)}
        if new:
            await enqueue_metadata(session, series)
        if reclassify is not None and (series.provider_data.get("detached") or series.locked):
            return []
        season_number, first = int(match[1]), int(match[2])
        last = int(match[3]) if match[3] else first
        season, _ = await _local_item(
            session,
            library,
            "season",
            f"Season {season_number}",
            batch=batch,
            parent=series,
            series=series,
            season=season_number,
        )
        if reclassify is not None:
            assert batch is not None
            siblings = await batch.siblings(session, season, "episode")
            if siblings[season_number, first] or season.locked:
                return []
            # Preserve the physical link, playback state, ratings and item URL.
            reclassify.kind = "episode"
            reclassify.parent_id = season.id
            reclassify.series_id = series.id
            reclassify.season_number = season_number
            reclassify.episode_number = first
            reclassify.metadata_library_id = library.id
            reclassify.metadata_locale = library.metadata_locale
            reclassify.title = f"{title} — S{season_number:02d}E{first:02d}"
            reclassify.provider_data = {}
            reclassify.generation += 1
            reclassify.revision += 1
            siblings[season_number, first].append(reclassify)
            if not new and series.metadata_status != "pending":
                await enqueue_metadata(session, series, force=True)
            return [reclassify]
        for number in range(first, last + 1):
            item, created = await _local_item(
                session,
                library,
                "episode",
                f"{title} — S{season_number:02d}E{number:02d}",
                batch=batch,
                parent=season,
                series=series,
                season=season_number,
                episode=number,
                available=available,
            )
            if created and not new and series.metadata_status != "pending" and not series.provider_data.get("detached"):
                await enqueue_metadata(session, series, force=True)
            items.append(item)
    elif is_tv_library:
        relative = path.relative_to(Path(library.path))
        name = relative.parts[0] if len(relative.parts) > 1 else library.name
        absolute = None
        if library.metadata_profile == "anime":
            prefix, absolute = absolute_episode(path.stem)
            name = prefix if len(relative.parts) == 1 and prefix and absolute else anime_name(name)
        title, year, identifiers = parse_name(name)
        series, new = await find_series(title, year, identifiers)
        if new:
            directory = Path(library.path) / relative.parts[0] if len(relative.parts) > 1 else Path(library.path)
            series.provider_data = {**series.provider_data, "directory": str(directory)}
        item = MediaItem(
            kind="episode",
            parent_id=series.id,
            series_id=series.id,
            title=path.stem,
            first_available_at=available,
            metadata_library_id=library.id,
            metadata_locale=library.metadata_locale,
            metadata_status="needs_identification",
            provider_data={"absolute_number": absolute},
        )
        session.add(item)
        await session.flush()
        if new or (series.metadata_status != "pending" and not series.provider_data.get("detached")):
            await enqueue_metadata(session, series, force=not new)
        items.append(item)
    else:
        title, year, identifiers = movie_name(path, Path(library.path), anime=library.metadata_profile == "anime")
        item, new = await _local_item(
            session, library, "movie", title, batch=batch, year=year, provider_ids=identifiers, available=available
        )
        if new:
            # The row was just inserted in this transaction, so generation zero is unique.
            session.add(MetadataJob(item_id=item.id, generation=item.generation))
        items.append(item)
    for position, item in enumerate(items):
        session.add(MediaItemFile(item_id=item.id, media_file_id=file.id, position=position))
        if item.first_available_at is None and file.deleted_at is None:
            item.first_available_at = file.created_at or datetime.now(UTC).replace(tzinfo=None)
    await session.flush()
    if len(items) == 1:
        # Seed only unambiguous associations; keep physical positions untouched.
        views = (
            batch.views[file.id]
            if batch
            else await session.scalars(select(MediaView).where(MediaView.media_file_id == file.id))
        )
        for old in views:
            state = await session.get(UserItemState, (old.user_id, items[0].id))
            if state is None:
                session.add(
                    UserItemState(
                        user_id=old.user_id,
                        item_id=items[0].id,
                        watched=old.watched,
                        watched_at=old.completed_at,
                        last_activity_at=old.last_viewed_at
                        if old.position_seconds > 0 or old.watched or old.resume_active
                        else None,
                        state_revision=old.state_revision,
                    )
                )
            elif old.watched and state.state_revision == 0:
                state.watched = True
                state.watched_at = state.watched_at or old.completed_at
    return items


async def discover_items(limit: int = 100, session_factory=async_session_maker) -> int:
    """Physical rows form a durable discovery backlog, including after restart."""
    async with _discovery_lock, session_factory() as session:
        libraries = list(await session.scalars(select(Library)))
        files = list(
            await session.scalars(
                select(MediaFile)
                .where(
                    MediaFile.deleted_at.is_(None),
                    MediaFile.trailer_for.is_(None),
                    select(Library.id)
                    .where(
                        func.substr(MediaFile.file_path, 1, func.length(func.rtrim(Library.path, "/")) + 1)
                        == func.rtrim(Library.path, "/").concat("/")
                    )
                    .exists(),
                    ~select(MediaItemFile.item_id).where(MediaItemFile.media_file_id == MediaFile.id).exists(),
                )
                .order_by(MediaFile.id)
                .limit(limit)
            )
        )
        if not files:
            return 0
        with activity.track("discovery"):
            batch = _DiscoveryBatch(files)
            for view in await session.scalars(
                select(MediaView).where(MediaView.media_file_id.in_([f.id for f in files]))
            ):
                if view.media_file_id is not None:
                    batch.views[view.media_file_id].append(view)
            for file in files:
                await attach_file(session, file, libraries, batch=batch)
            await session.commit()
        activity.catalogue_changed()
        return len(files)


async def recover_misclassified_episodes(session: AsyncSession, library: Library) -> int:
    """A newly configured TV folder may already have been scanned by a movie library."""
    if library.library_type not in {"show", "tv_show"} or not library.enabled:
        return 0
    other = aliased(MediaItemFile)
    candidates = (
        select(MediaItem, MediaFile)
        .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            library_file_filter(library.path),
            MediaFile.deleted_at.is_(None),
            MediaFile.trailer_for.is_(None),
            MediaFile.file_name.regexp_match(EPISODES.pattern),
            MediaItem.kind == "movie",
            MediaItem.metadata_status == "needs_identification",
            MediaItem.locked.is_(False),
            MediaItem.collection_id.is_(None),
            ~select(other.item_id)
            .where(
                or_(
                    and_(other.item_id == MediaItem.id, other.media_file_id != MediaFile.id),
                    and_(other.media_file_id == MediaFile.id, other.item_id != MediaItem.id),
                )
            )
            .exists(),
        )
        .order_by(MediaItem.id)
    )
    recovered = cursor = 0
    async with _discovery_lock:
        while rows := (await session.execute(candidates.where(MediaItem.id > cursor).limit(100))).all():
            libraries = list(await session.scalars(select(Library)))
            batch = _DiscoveryBatch([])
            for item, file in rows:
                cursor = item.id
                if item.provider_ids or item.locked_fields or item.provider_data.get("detached"):
                    continue
                owners = [root for root in libraries if Path(file.file_path).is_relative_to(root.path)]
                if max(owners, key=lambda root: len(root.path.rstrip("/")), default=None) != library:
                    continue
                # A concurrent edit or manual refresh wins over automatic reclassification.
                claimed = await session.scalar(
                    update(MediaItem)
                    .where(
                        MediaItem.id == item.id,
                        MediaItem.revision == item.revision,
                        MediaItem.generation == item.generation,
                        MediaItem.metadata_status == "needs_identification",
                    )
                    .values(updated_at=MediaItem.updated_at)
                    .returning(MediaItem.id)
                )
                if claimed is not None and await attach_file(session, file, [library], batch=batch, reclassify=item):
                    recovered += 1
            await session.commit()
    return recovered
