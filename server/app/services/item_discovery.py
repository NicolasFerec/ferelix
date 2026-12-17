"""Incrementally attach physical files to local editorial identities, without networking."""

import asyncio
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.database import async_session_maker
from app.models import (
    Library,
    MediaFile,
    MediaItem,
    MediaItemFile,
    MediaView,
    MetadataJob,
    PlaybackSession,
    PlaybackSessionStatus,
    UserItemState,
)
from app.services import activity
from app.services.library_paths import library_file_filter
from app.services.media_access import MEDIA_ACCESS_IDLE_TIMEOUT
from app.services.media_names import (
    EPISODES,
    absolute_episode,
    clean_release_name,
    movie_name,
    parse_name,
    parse_series_name,
    split_series_country,
)
from app.services.metadata import enqueue_metadata

_discovery_lock = asyncio.Lock()


@dataclass
class _DiscoveryBatch:
    files: list[MediaFile]
    views: dict[int, list[MediaView]] = field(default_factory=lambda: defaultdict(list))
    previous_states: dict[int, list[UserItemState]] = field(default_factory=lambda: defaultdict(list))
    series: dict[tuple, MediaItem] = field(default_factory=dict)
    children: dict[tuple[int, str], dict[tuple, list[MediaItem]]] = field(default_factory=dict)

    movie_titles: set[str] | None = None

    async def unseen_movie(self, session: AsyncSession, title: str) -> bool:
        # Only skip identity resolution when the existing SQL predicate cannot match.
        if self.movie_titles is None:
            names = {
                parse_name(name)[0].lower()
                for f in self.files
                for name in (Path(f.file_path).stem, clean_release_name(Path(f.file_path).stem))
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


def _title_match(kind: str, title: str, directory: Path | None):
    original = func.lower(MediaItem.provider_data["discovery"]["title"].as_string())
    if kind == "series":
        base, country = split_series_country(title)
        if country:
            # Regional editions may have exactly the same translated title. Prefer
            # their stable discovery identity, including pre-upgrade bracket loss.
            codes = (country, "UK") if country == "GB" else (country,)
            legacy = [f"{base} {opening}{code}".lower() for code in codes for opening in ("(", "[")]
            match = original.in_([title.lower(), *legacy]) | (
                original.is_(None) & (func.lower(MediaItem.title) == title.lower())
            )
            if directory:
                # The old parser dropped tags after the year and truncated
                # aliases before it. Only trust a bare title in the same folder.
                old_title = parse_name(clean_release_name(directory.name))[0]
                match |= (MediaItem.provider_data["directory"].as_string() == str(directory)) & (
                    original == old_title.lower()
                )
            return match
    return (
        (func.lower(MediaItem.title) == title.lower())
        | (func.lower(MediaItem.original_title) == title.lower())
        | (original == title.lower())
    )


async def _local_item(
    session: AsyncSession,
    library: Library,
    kind: str,
    title: str,
    *,
    batch: _DiscoveryBatch | None = None,
    directory: Path | None = None,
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
        title_match = _title_match(kind, title, directory)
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


def _file_owner(file: MediaFile, libraries: list[Library]) -> tuple[Library, Path] | None:
    owners = [
        (library, Path(root))
        for library in libraries
        for root in library.paths
        if file.file_path.startswith(root.rstrip("/") + "/")
    ]
    return max(owners, key=lambda entry: len(entry[1].parts), default=None)


async def attach_file(  # ruff: ignore[complex-structure]
    session: AsyncSession, file: MediaFile, libraries: list[Library], *, batch: _DiscoveryBatch | None = None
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
    owner = _file_owner(file, libraries)
    if not owner:
        return []
    library, root = owner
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
        directory = root / relative.parts[0] if len(relative.parts) > 1 else None
        result, created = await _local_item(
            session, library, "series", title, year=year, provider_ids=identifiers, directory=directory
        )
        if created:
            result.provider_data = {**result.provider_data, "directory": str(directory or root)}
        if batch:
            batch.series[key] = result
        return result, created

    if is_tv_library and match:
        relative = path.relative_to(root)
        series_name = relative.parts[0] if len(relative.parts) > 1 else path.stem[: match.start()]
        title, year, identifiers = parse_series_name(clean_release_name(series_name))
        series, new = await find_series(title, year, identifiers)
        if new:
            await enqueue_metadata(session, series)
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
        relative = path.relative_to(root)
        name = relative.parts[0] if len(relative.parts) > 1 else library.name
        prefix, absolute = absolute_episode(path.stem)
        name = prefix if len(relative.parts) == 1 and prefix and absolute else clean_release_name(name)
        title, year, identifiers = parse_series_name(name)
        series, new = await find_series(title, year, identifiers)
        if absolute:
            item, created = await _local_item(
                session,
                library,
                "episode",
                path.stem,
                batch=batch,
                parent=series,
                series=series,
                episode=absolute,
                available=available,
            )
            if created:
                item.order_confirmed = True
                item.metadata_status = "ready"
        else:
            item = MediaItem(
                kind="episode",
                parent_id=series.id,
                series_id=series.id,
                title=path.stem,
                first_available_at=available,
                metadata_library_id=library.id,
                metadata_locale=library.metadata_locale,
                metadata_status="needs_identification",
            )
            session.add(item)
            await session.flush()
        if new or (series.metadata_status != "pending" and not series.provider_data.get("detached")):
            await enqueue_metadata(session, series, force=not new)
        items.append(item)
    else:
        title, year, identifiers = movie_name(path, root)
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
        # A manual watched flag may exist only on the previous editorial item.
        if batch:
            for state in batch.previous_states[file.id]:
                if await session.get(UserItemState, (state.user_id, items[0].id)) is None:
                    session.add(
                        UserItemState(
                            user_id=state.user_id,
                            item_id=items[0].id,
                            watched=state.watched,
                            watched_at=state.watched_at,
                            state_revision=state.state_revision,
                            last_activity_at=state.last_activity_at,
                        )
                    )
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


async def _discovery_batch(session: AsyncSession, files: list[MediaFile]) -> _DiscoveryBatch:
    batch = _DiscoveryBatch(files)
    for view in await session.scalars(select(MediaView).where(MediaView.media_file_id.in_([f.id for f in files]))):
        if view.media_file_id is not None:
            batch.views[view.media_file_id].append(view)
    return batch


async def _preserve_shared_origins(session: AsyncSession, item_ids: set[int]) -> set[int]:
    """Remember multiple versions before deleting links, even across restarts."""
    shared = (
        select(MediaItemFile.item_id)
        .where(MediaItemFile.item_id.in_(item_ids))
        .group_by(MediaItemFile.item_id)
        .having(func.count() > 1)
    )
    flag = "recovered_from_multiple_files"
    ambiguous = set()
    for movie in await session.scalars(
        select(MediaItem).where(
            MediaItem.id.in_(item_ids),
            or_(MediaItem.id.in_(shared), MediaItem.provider_data[flag].as_boolean().is_(True)),
        )
    ):
        if not movie.provider_data.get(flag):
            movie.provider_data = {**movie.provider_data, flag: True}
        ambiguous.add(movie.id)
    return ambiguous


async def recover_orphan_movies(session: AsyncSession, library: Library, roots: list[str]) -> int:
    """Reclassify files from a deleted movie library under their current TV owner."""
    if library.library_type not in {"show", "tv_show"} or not library.enabled:
        return 0
    other = aliased(MediaItemFile)
    candidates = (
        select(MediaFile, MediaItemFile)
        .select_from(MediaItem)
        .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            MediaItem.metadata_library_id.is_(None),
            MediaItem.kind == "movie",
            MediaItem.locked.is_(False),
            MediaFile.deleted_at.is_(None),
            MediaFile.trailer_for.is_(None),
            library_file_filter(roots),
            ~select(other.item_id).where(other.media_file_id == MediaFile.id, other.item_id != MediaItem.id).exists(),
            ~select(PlaybackSession.id)
            # Dashboard visibility expires sooner than access to an existing stream.
            .where(
                PlaybackSession.media_file_id == MediaFile.id,
                PlaybackSession.status == PlaybackSessionStatus.ACTIVE,
                PlaybackSession.last_heartbeat_at > datetime.now(UTC).replace(tzinfo=None) - MEDIA_ACCESS_IDLE_TIMEOUT,
            )
            .exists(),
        )
        .order_by(MediaFile.id)
        .limit(100)
    )
    recovered = cursor = 0
    # Hold the discovery lock only for one transaction. Other consumers never
    # observe an unlinked file, even if a later batch fails or the server stops.
    while True:
        async with _discovery_lock:
            rows = (await session.execute(candidates.where(MediaFile.id > cursor))).all()
            if not rows:
                break
            cursor = rows[-1][0].id
            libraries = list(await session.scalars(select(Library).execution_options(populate_existing=True)))
            if not library.enabled or library.library_type not in {"show", "tv_show"}:
                break
            eligible = [
                (file, link)
                for file, link in rows
                if (owner := _file_owner(file, libraries)) and owner[0].id == library.id
            ]
            if not eligible:
                continue
            batch = await _discovery_batch(session, [file for file, _ in eligible])
            ambiguous = await _preserve_shared_origins(session, {link.item_id for _, link in eligible})
            states = (
                select(MediaItemFile.media_file_id, UserItemState)
                .join(UserItemState, UserItemState.item_id == MediaItemFile.item_id)
                .where(
                    MediaItemFile.media_file_id.in_([file.id for file in batch.files]),
                    MediaItemFile.item_id.not_in(ambiguous),
                )
            )
            for file_id, state in await session.execute(states):
                batch.previous_states[file_id].append(state)
            for file, link in eligible:
                if await attach_file(session, file, libraries, batch=batch):
                    await session.delete(link)
                    recovered += 1
            await session.commit()
        activity.catalogue_changed()
    return recovered


async def discover_items(limit: int = 100, session_factory=async_session_maker) -> int:
    """Physical rows form a durable discovery backlog, including after restart."""
    async with _discovery_lock, session_factory() as session:
        libraries = list(await session.scalars(select(Library)))
        if not libraries:
            return 0
        query = select(MediaFile).where(
            MediaFile.deleted_at.is_(None),
            MediaFile.trailer_for.is_(None),
            library_file_filter([path for library in libraries for path in library.paths]),
            ~select(MediaItemFile.item_id).where(MediaItemFile.media_file_id == MediaFile.id).exists(),
        )
        files = list(await session.scalars(query.order_by(MediaFile.id).limit(limit)))
        progress = activity.queues["discovery"]
        if len(files) < limit:
            progress.observe(len(files))
        elif progress.needs_sample(len(files), 10):
            progress.observe(await session.scalar(query.with_only_columns(func.count(MediaFile.id))) or 0)
        if not files:
            return 0
        with activity.track("discovery", queue="discovery"):
            batch = await _discovery_batch(session, files)
            for index, file in enumerate(files):
                if index:
                    progress.finish()
                await attach_file(session, file, libraries, batch=batch)
            await session.commit()
        activity.catalogue_changed()
        return len(files)


async def recover_absolute_numbers(session: AsyncSession, library: Library) -> bool:
    """Revisit unresolved direct children without replacing file links or user state."""
    if library.library_type not in {"show", "tv_show"} or not library.enabled:
        return False
    rows = await session.execute(
        select(MediaItem, MediaFile.file_path)
        .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(
            MediaItem.metadata_library_id == library.id,
            MediaItem.kind == "episode",
            MediaItem.metadata_status == "needs_identification",
            MediaItem.parent_id == MediaItem.series_id,
            MediaItem.season_number.is_(None),
            MediaItem.episode_number.is_(None),
            MediaItem.locked.is_(False),
            MediaFile.deleted_at.is_(None),
            library_file_filter(library.paths),
        )
    )
    candidates: dict[MediaItem, set[int | None]] = defaultdict(set)
    for item, path in rows:
        candidates[item].add(absolute_episode(Path(path).stem)[1])
    roots = set()
    for item, numbers in candidates.items():
        if len(numbers) != 1 or None in numbers or {"episode_number", "season_number"} & set(item.locked_fields):
            continue
        item.episode_number = numbers.pop()
        item.order_confirmed = True
        item.metadata_status = "ready"
        item.revision += 1
        roots.add(item.series_id)
    if roots:
        for series in await session.scalars(select(MediaItem).where(MediaItem.id.in_(roots))):
            if series.metadata_status != "pending" and not series.locked and not series.provider_data.get("detached"):
                await enqueue_metadata(session, series, force=True)
    return bool(roots)


async def index_new_files(session: AsyncSession, files: list[MediaFile]) -> None:
    """Commit a bounded set of new files and their local hierarchy together."""
    async with _discovery_lock:
        libraries = list(await session.scalars(select(Library)))
        session.add_all(files)
        await session.flush()
        batch = _DiscoveryBatch(files)
        for file in files:
            await attach_file(session, file, libraries, batch=batch)
        await session.commit()
    activity.catalogue_changed()
