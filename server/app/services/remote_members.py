"""Read-only provider entries. Never persist these as playable or editable items."""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any, NamedTuple

from sqlalchemy import func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.metadata import ItemCardSchema, MediaItem

if TYPE_CHECKING:
    from app.services.metadata.types import MetadataProposal


class OrderEntry(NamedTuple):
    """Read-only order projection for batches of thousands of episodes."""

    id: int
    revision: int
    kind: str
    metadata_library_id: int | None
    parent_id: int | None
    series_id: int | None
    collection_id: int | None
    release_date: date | None
    season_number: int | None
    episode_number: int | None
    hierarchy_complete: bool
    order_confirmed: bool
    first_available_at: datetime | None


def reference(child: MetadataProposal) -> dict[str, Any]:
    fields = child.fields
    released = fields.get("release_date")
    image = child.artwork.get("poster" if child.kind == "movie" else "backdrop")
    return {
        "title": fields.get("title") or "",
        "provider_ids": fields.get("provider_ids", {}),
        "episode_number": fields.get("episode_number"),
        "release_date": released.isoformat() if released else None,
        "image": image if image and image.startswith("https://image.tmdb.org/t/p/") else None,
        "overview": fields.get("overview") if child.kind == "episode" else None,
        "score": child.tmdb_score or None,
    }


def save_references(parent: MediaItem, entries: list[dict[str, Any]]) -> None:
    data = parent.provider_data or {}
    if data.get("remote_members", []) != entries:
        parent.revision += 1
        parent.provider_data = {**data, "remote_members": entries}


def member_card(parent: MediaItem | OrderEntry, entry: dict[str, Any]) -> ItemCardSchema:
    movie = parent.kind == "collection"
    number = entry["episode_number"]
    released = date.fromisoformat(entry["release_date"]) if entry["release_date"] else None
    # Keys are scoped to this parent. Negative keys cannot alias a persisted item.
    return ItemCardSchema(
        id=-int(entry["provider_ids"]["tmdb"]) if movie else -(number + 1),
        remote=True,
        remote_revision=parent.revision,
        remote_movie_id=int(entry["provider_ids"]["tmdb"]) if movie else None,
        kind="movie" if movie else "episode",
        title=entry["title"],
        collection_id=parent.id if movie else None,
        parent_id=None if movie else parent.id,
        series_id=parent.series_id,
        season_number=parent.season_number,
        episode_number=number,
        poster_url=entry["image"],
        release_date=released,
        year=released.year if released else None,
        tmdb_score=entry["score"],
        availability="upcoming" if released and released > datetime.now(UTC).date() else "missing",
        metadata_status="ready",
    )


async def missing_slots(
    session: AsyncSession, roots: list[MediaItem], items: Sequence[MediaItem | OrderEntry]
) -> list[ItemCardSchema]:
    """Restore missing slots before ordering, including the end of a season."""
    parents = {p.id: p for p in [*roots, *items] if p.kind in ("season", "collection")}
    if not parents:
        return []
    slots = []
    occupied = {(i.parent_id, i.episode_number) for i in items if i.kind == "episode"}
    rows = await session.execute(
        select(MediaItem.id, MediaItem.provider_data["remote_members"]).where(MediaItem.id.in_(parents))
    )
    for key, entries in rows:
        parent = parents[key]
        for entry in entries or []:
            if (key, entry["episode_number"]) in occupied:
                continue
            slots.append(member_card(parent, entry))
    return slots


def released_references():
    """SQL counterpart to missing_slots. Newly scanned episodes already occupy their
    slot during the interval before the next provider refresh."""
    parent = aliased(MediaItem)
    local = aliased(MediaItem)
    entries = func.json_each(parent.provider_data, "$.remote_members").table_valued("value")
    released = func.json_extract(entries.c.value, "$.release_date")
    occupied = (
        select(local.id)
        .where(
            local.parent_id == parent.id,
            func.likely(local.kind == "episode"),
            local.episode_number == func.json_extract(entries.c.value, "$.episode_number"),
        )
        .correlate(parent, entries)
        .exists()
    )
    return (
        select(parent.id.label("parent_id"), parent.series_id, parent.kind, released.label("released"))
        .select_from(parent)
        .join(entries, true())
        .where(
            func.likely(parent.kind.in_(("season", "collection"))),
            or_(released.is_(None), released <= datetime.now(UTC).date().isoformat()),
            or_(parent.kind == "collection", ~occupied),
        )
        .subquery()
    )
