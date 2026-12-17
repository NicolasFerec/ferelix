"""Lock-aware provider merges and identity-preserving catalogue reconciliation."""

import asyncio
import hashlib
import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.metadata import (
    Artwork,
    EpisodeArtworkJob,
    ItemRating,
    MediaItem,
    MediaItemFile,
    ReaderTastes,
    UserItemState,
)
from app.models.playback_session import PlaybackSession
from app.services.collections import transfer_memberships
from app.services.remote_members import reference, save_references

from .files import artwork_path
from .types import EDITABLE_FIELDS, IdentificationRequired, MetadataConflict, MetadataProposal


def content_hash(fields: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def merge_proposal(item: MediaItem, proposal: MetadataProposal, mode: str = "unlocked") -> dict[str, Any]:
    """Pure merge preserves manual empty values and every locked field, including identity."""
    if item.locked:
        return {}
    values: dict[str, Any] = {}
    provenance = dict(item.provenance or {})
    for name, value in proposal.fields.items():
        if name not in EDITABLE_FIELDS or name in (item.locked_fields or []):
            continue
        if mode == "missing" and getattr(item, name) not in (None, "", [], {}):
            continue
        if value is None or (name == "title" and not value):
            continue
        if name == "provider_ids":
            value = {**(item.provider_ids or {}), **value}
        values[name] = value
        provenance[name] = proposal.provenance.get(name, {"source": "provider"})
    values["provenance"] = provenance
    values["locked_fields"] = sorted(set(item.locked_fields or []) | set(proposal.locked_fields))
    values["locked"] = proposal.locked
    values["order_confirmed"] = proposal.order_confirmed or item.order_confirmed
    values["hierarchy_complete"] = proposal.hierarchy_complete or item.hierarchy_complete
    values["revision"] = item.revision + 1
    values["content_hash"] = content_hash({name: values.get(name, getattr(item, name)) for name in EDITABLE_FIELDS})
    values["metadata_status"] = "ready"
    values["provider_data"] = {
        **(item.provider_data or {}),
        "unmatched_count": 0,
        "last_proposal": {
            "fields": json.loads(json.dumps(proposal.fields, default=str)),
            "provenance": proposal.provenance,
        },
    }
    _merge_tmdb_data(values["provider_data"], proposal, mode)
    return values


def _merge_tmdb_data(data: dict[str, Any], proposal: MetadataProposal, mode: str) -> None:
    tmdb_id = proposal.fields.get("provider_ids", {}).get("tmdb")
    if proposal.series_status and tmdb_id:
        data["series_status"] = {
            "tmdb": tmdb_id,
            "value": proposal.series_status,
            "air_dates": [day.isoformat() for day in proposal.episode_air_dates],
        }
        data["series_ended"] = proposal.series_status in ("ended", "canceled")
    if proposal.tmdb_score is not None and tmdb_id:
        previous = data.get("tmdb_score", {})
        fill_count = previous.get("vote_count") is None and previous.get("value") == proposal.tmdb_score
        if mode != "missing" or previous.get("tmdb") != tmdb_id or fill_count:
            if proposal.tmdb_score:
                data["tmdb_score"] = {
                    "tmdb": tmdb_id,
                    "value": proposal.tmdb_score,
                    "vote_count": proposal.tmdb_vote_count,
                }
            else:
                data.pop("tmdb_score", None)
    if proposal.trailers is not None and tmdb_id:
        previous = data.get("trailers", {})
        locale = proposal.fields.get("metadata_locale")
        if mode != "missing" or previous.get("tmdb") != tmdb_id or previous.get("locale") != locale:
            data.pop("trailer", None)
            if proposal.trailers:
                data["trailers"] = {"tmdb": tmdb_id, "locale": locale, "videos": proposal.trailers}
            else:
                data.pop("trailers", None)
    if proposal.certifications is not None:
        key = f"{proposal.kind}_ratings"
        existing = data.get(key, {})
        ratings = proposal.certifications
        if mode == "missing" and existing.get("tmdb") == tmdb_id:
            ratings = {**ratings, **existing.get("countries", {})}
        data[key] = {"tmdb": tmdb_id, "countries": ratings}


async def _save_proposal(
    session: AsyncSession,
    item: MediaItem,
    proposal: MetadataProposal,
    generation: int,
    revision: int,
    mode: str = "unlocked",
    *,
    manual: bool = False,
    existing_still: str | None = None,
    pending_still: EpisodeArtworkJob | None = None,
) -> None:
    values = merge_proposal(item, proposal, mode)
    if item.locked and item.kind in {"series", "season", "collection"}:
        values = {
            "revision": item.revision + 1,
            "hierarchy_complete": proposal.hierarchy_complete or item.hierarchy_complete,
            "order_confirmed": proposal.order_confirmed or item.order_confirmed,
            "metadata_status": "ready",
        }
    if not values:
        return
    # Compare effective values, including locks and provenance. The hash alone
    # cannot distinguish changes in authority over an otherwise identical field.
    changed = any(getattr(item, name) != value for name, value in values.items() if name != "revision")
    if changed:
        result = await session.execute(
            update(MediaItem)
            .where(MediaItem.id == item.id, MediaItem.generation == generation, MediaItem.revision == revision)
            .values(**values)
            .returning(MediaItem.id)
            .execution_options(synchronize_session=False)
        )
        if result.scalar_one_or_none() is None:
            raise MetadataConflict("Discarded metadata fetched before an administrator change")
        await session.refresh(item)
    elif item.generation != generation or item.revision != revision:
        raise MetadataConflict("Item changed during metadata refresh")
    if existing_still and (existing_still == proposal.deferred_still or mode == "missing"):
        # A no-op keeps the revision, so explicitly revoke an older download's claim.
        if pending_still and pending_still.mode != "export":
            await session.delete(pending_still)
        return
    if proposal.deferred_still and not item.locked and "backdrop" not in item.locked_fields:
        await session.merge(
            EpisodeArtworkJob(
                item_id=item.id,
                source=proposal.deferred_still,
                manual=manual,
                generation=item.generation,
                revision=item.revision,
                mode=mode,
                attempts=0,
                next_attempt_at=datetime.now(UTC).replace(tzinfo=None),
            )
        )


async def _save_children(
    session: AsyncSession,
    parent: MediaItem,
    proposal: MetadataProposal,
    series_id: int,
    mode: str = "unlocked",
    placeholders: list[MediaItem] | None = None,
    placements: dict[int, tuple[int, int]] | None = None,
    *,
    manual: bool = False,
) -> None:
    existing = list(await session.scalars(select(MediaItem).where(MediaItem.parent_id == parent.id)))
    stills: dict[int, tuple[str, EpisodeArtworkJob | None]] = {}
    if existing and any(child.deferred_still for child in proposal.children):
        rows = (
            await session.execute(
                select(Artwork.item_id, Artwork.source, Artwork.path, EpisodeArtworkJob)
                .join(MediaItem, MediaItem.id == Artwork.item_id)
                .outerjoin(EpisodeArtworkJob, EpisodeArtworkJob.item_id == Artwork.item_id)
                .where(MediaItem.parent_id == parent.id, Artwork.role == "backdrop")
            )
        ).all()
        stills = await asyncio.to_thread(
            lambda: {key: (source, pending) for key, source, path, pending in rows if artwork_path(path).is_file()}
        )
    missing = []
    for child in proposal.children:
        identifiers = child.fields.get("provider_ids", {})
        match = next(
            (
                item
                for item in existing
                if item.kind == child.kind
                and any(
                    identifier == (item.provider_ids or {}).get(provider)
                    for provider, identifier in identifiers.items()
                    if provider != "anidb"
                )
            ),
            None,
        )
        if match is None:
            number_field = "season_number" if child.kind == "season" else "episode_number"
            match = next(
                (
                    item
                    for item in existing
                    if item.kind == child.kind and getattr(item, number_field) == child.fields.get(number_field)
                ),
                None,
            )
            if match and any(
                provider in (match.provider_ids or {}) and match.provider_ids[provider] != identifier
                for provider, identifier in identifiers.items()
            ):
                raise IdentificationRequired("Episode numbering conflicts with existing identification")
        if child.kind == "episode" and placeholders and placements:
            match = await _adopt_absolute(session, match, parent, child, placeholders, placements)
        if match is None and child.kind == "episode":
            missing.append(reference(child))
            continue
        if match is None:
            match = MediaItem(
                kind=child.kind,
                parent_id=parent.id,
                series_id=series_id,
                metadata_library_id=parent.metadata_library_id,
                title="",
                metadata_locale=parent.metadata_locale,
            )
            session.add(match)
            await session.flush()
            existing.append(match)
        still, pending = stills.get(match.id, (None, None))
        await _save_proposal(
            session,
            match,
            child,
            match.generation,
            match.revision,
            mode,
            manual=manual,
            existing_still=still,
            pending_still=pending,
        )
        await _save_artwork(session, match, child.prepared_artwork, mode)
        if child.children or (child.kind == "season" and child.hierarchy_complete):
            await _save_children(session, match, child, series_id, mode, placeholders, placements, manual=manual)
    if parent.kind == "season":
        save_references(parent, missing)


async def _adopt_absolute(
    session: AsyncSession,
    target: MediaItem | None,
    parent: MediaItem,
    child: MetadataProposal,
    placeholders: list[MediaItem],
    placements: dict[int, tuple[int, int]],
) -> MediaItem | None:
    coordinate = (child.fields.get("season_number"), child.fields.get("episode_number"))
    candidates = [
        item
        for item in placeholders
        if placements.get((item.provider_data or {}).get("absolute_number", -1)) == coordinate
    ]
    if len(candidates) != 1:
        return target
    source = candidates[0]
    if source.locked or set(source.locked_fields or []) & {"season_number", "episode_number"}:
        return target
    if target is not None and target.id != source.id:
        has_files = await session.scalar(
            select(MediaItemFile.item_id).where(MediaItemFile.item_id == target.id).limit(1)
        )
        has_state = await session.scalar(
            select(UserItemState.item_id).where(UserItemState.item_id == target.id).limit(1)
        )
        if target.locked or target.locked_fields or has_files or has_state:
            source.metadata_status = "needs_identification"
            return target
        await transfer_memberships(session, target, source)
        await session.delete(target)
        await session.flush()
    source.parent_id = parent.id
    source.season_number, source.episode_number = coordinate
    placeholders.remove(source)
    return source


async def _save_artwork(
    session: AsyncSession, item: MediaItem, assets: dict[str, tuple[str, str, str]], mode: str
) -> None:
    for role, (location, digest, source) in assets.items():
        if item.locked or role in (item.locked_fields or []):
            continue
        art = await session.scalar(select(Artwork).where(Artwork.item_id == item.id, Artwork.role == role))
        if mode == "missing" and art is not None:
            continue
        if art is None:
            art = Artwork(item_id=item.id, role=role)
            session.add(art)
        art.path, art.sha256, art.source = location, digest, source
        art.language = None


async def _save_collection(
    session: AsyncSession, owner: MediaItem, proposal: MetadataProposal, mode: str, *, refresh_members: bool = False
) -> None:
    identifier = proposal.fields["provider_ids"]["tmdb"]
    identifiers = {identifier, *(child.fields["provider_ids"]["tmdb"] for child in proposal.children)}
    existing = list(
        await session.scalars(
            select(MediaItem).where(
                MediaItem.metadata_library_id == owner.metadata_library_id,
                MediaItem.kind.in_(["collection", "movie"]),
                MediaItem.provider_ids["tmdb"].as_string().in_(identifiers),
            )
        )
    )
    collection = next(
        (row for row in existing if row.kind == "collection" and (row.provider_ids or {}).get("tmdb") == identifier),
        None,
    )
    if collection is None:
        collection = MediaItem(
            kind="collection",
            metadata_library_id=owner.metadata_library_id,
            title="",
            metadata_locale=owner.metadata_locale,
        )
        session.add(collection)
        await session.flush()
    await _save_proposal(session, collection, proposal, collection.generation, collection.revision, mode)
    await _save_artwork(session, collection, proposal.prepared_artwork, mode)
    linked_ids = set(
        await session.scalars(
            select(MediaItemFile.item_id).where(MediaItemFile.item_id.in_([row.id for row in existing]))
        )
    )
    missing = []
    for child in proposal.children:
        movie_id = child.fields["provider_ids"]["tmdb"]
        matches = [row for row in existing if row.kind == "movie" and (row.provider_ids or {}).get("tmdb") == movie_id]
        # Keep the item whose job is being applied: deleting it would cascade to that job.
        movie = min(matches, key=lambda row: (row.id != owner.id, row.id not in linked_ids, row.id), default=None)
        if movie is not None:
            for duplicate in matches:
                if duplicate.id != movie.id and duplicate.collection_id in (None, collection.id):
                    await _merge_collection_movie(session, movie, duplicate, owner.id)
        if movie is None:
            missing.append(reference(child))
            continue
        if not movie.locked and "collections" not in movie.locked_fields:
            movie.collection_id = collection.id
        member_mode = mode if refresh_members else "missing"
        await _save_proposal(session, movie, child, movie.generation, movie.revision, member_mode)
        await _save_artwork(session, movie, child.prepared_artwork, member_mode)
    save_references(collection, missing)


async def _merge_collection_movie(session: AsyncSession, movie: MediaItem, duplicate: MediaItem, owner_id: int) -> None:
    """Consolidate two entries with the same provider identity into one movie."""
    for entry in sorted((movie, duplicate), key=lambda row: row.id):
        claimed = await session.scalar(
            update(MediaItem)
            .where(MediaItem.id == entry.id, MediaItem.revision == entry.revision)
            .values(revision=MediaItem.revision + 1, generation=MediaItem.generation + int(entry.id != owner_id))
            .returning(MediaItem.id)
        )
        if claimed is None:
            raise MetadataConflict("Movie identity changed during collection reconciliation")

    ids = (movie.id, duplicate.id)
    locks = set(movie.locked_fields)
    other_locks = set(duplicate.locked_fields)
    other_fields = EDITABLE_FIELDS if duplicate.locked and not movie.locked else EDITABLE_FIELDS & other_locks
    provenance = dict(movie.provenance)
    for field in other_fields - locks:
        if movie.locked:
            continue
        setattr(movie, field, getattr(duplicate, field))
        if field in duplicate.provenance:
            provenance[field] = duplicate.provenance[field]
    movie.provenance = provenance
    movie.locked_fields = sorted(locks | other_locks)
    movie.locked = movie.locked or duplicate.locked
    movie.content_hash = content_hash({field: getattr(movie, field) for field in EDITABLE_FIELDS})
    available = [stamp for stamp in (movie.first_available_at, duplicate.first_available_at) if stamp is not None]
    movie.first_available_at = min(available, default=None)
    if "collections" not in locks and not movie.locked:
        movie.collection_id = movie.collection_id or duplicate.collection_id
    await transfer_memberships(session, duplicate, movie)

    links = list(await session.scalars(select(MediaItemFile).where(MediaItemFile.item_id.in_(ids))))
    own_files = {link.media_file_id for link in links if link.item_id == movie.id}
    for link in links:
        if link.item_id == duplicate.id and link.media_file_id not in own_files:
            link.item_id = movie.id

    artwork = list(await session.scalars(select(Artwork).where(Artwork.item_id.in_(ids))))
    own_artwork = {art.role: art for art in artwork if art.item_id == movie.id}
    for art in artwork:
        if art.item_id != duplicate.id:
            continue
        current = own_artwork.get(art.role)
        if current is None:
            art.item_id = movie.id
        elif art.role not in locks and (art.role in other_locks or art.source == "manual"):
            current.path, current.sha256, current.language, current.source = (
                art.path,
                art.sha256,
                art.language,
                art.source,
            )

    await _merge_movie_ratings(session, movie.id, duplicate.id)
    await _merge_movie_watch_state(session, movie.id, duplicate.id)
    await session.execute(
        update(PlaybackSession)
        .where(PlaybackSession.item_id == duplicate.id)
        .values(item_id=movie.id, file_state_revision=None)
    )
    await session.flush()
    await session.delete(duplicate)
    await session.flush()


async def _merge_movie_ratings(session: AsyncSession, movie_id: int, duplicate_id: int) -> None:
    """Keep the latest rating per viewer, preferring the survivor on a tie."""
    ratings = list(await session.scalars(select(ItemRating).where(ItemRating.item_id.in_((movie_id, duplicate_id)))))
    retained = {row.user_id: row for row in ratings if row.item_id == movie_id}
    affected = []
    for row in ratings:
        if row.item_id != duplicate_id:
            continue
        affected.append(row.user_id)
        current = retained.get(row.user_id)
        if current is None:
            row.item_id = movie_id
        else:
            if row.updated_at > current.updated_at:
                current.stars = row.stars
                current.favorite_hidden = row.favorite_hidden
                current.updated_at = row.updated_at
            await session.delete(row)
    if affected:
        # An open favorites editor may still reference the old inferred favorite.
        await session.execute(
            update(ReaderTastes).where(ReaderTastes.user_id.in_(affected)).values(revision=ReaderTastes.revision + 1)
        )


async def _merge_movie_watch_state(session: AsyncSession, movie_id: int, duplicate_id: int) -> None:
    ids = (movie_id, duplicate_id)
    states = list(await session.scalars(select(UserItemState).where(UserItemState.item_id.in_(ids)).with_for_update()))
    own_states = {state.user_id: state for state in states if state.item_id == movie_id}
    for state in states:
        if state.item_id != duplicate_id:
            continue
        current = own_states.get(state.user_id)
        if current is None:
            state.item_id = movie_id
            state.state_revision += 1
        else:
            if (state.last_activity_at or state.watched_at or datetime.min) > (
                current.last_activity_at or current.watched_at or datetime.min
            ):
                current.watched, current.watched_at = state.watched, state.watched_at
                current.last_activity_at = state.last_activity_at
            current.state_revision = max(current.state_revision, state.state_revision) + 1
