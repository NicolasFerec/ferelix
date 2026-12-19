"""Manual collections can span libraries. Only the provider sequence drives autoplay."""

from collections.abc import Sequence

from sqlalchemy import delete, func, or_, select, union
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.metadata import CollectionMember, CollectionRef, MediaItem


def member_filter(collection_id: int):
    return or_(
        MediaItem.collection_id == collection_id,
        MediaItem.id.in_(select(CollectionMember.item_id).where(CollectionMember.collection_id == collection_id)),
    )


def manual_leaves(ids: Sequence[int] | None):
    """Expand seasons and series, deduplicating episodes also selected directly."""
    scope = CollectionMember.collection_id.in_(ids) if ids is not None else CollectionMember.collection_id.is_not(None)
    return union(*[
        select(CollectionMember.collection_id.label("container_id"), MediaItem.id.label("child_id"))
        .join(MediaItem, column == CollectionMember.item_id)
        .where(scope, func.likely(MediaItem.kind.in_(("movie", "episode"))))
        for column in (MediaItem.id, MediaItem.series_id, MediaItem.parent_id)
    ]).subquery()


async def memberships(session: AsyncSession, item: MediaItem, *, visible=None) -> list[CollectionRef]:
    if item.kind == "collection":
        return []
    query = select(MediaItem.id, MediaItem.title).where(
        MediaItem.kind == "collection",
        or_(
            MediaItem.id == item.collection_id,
            MediaItem.id.in_(select(CollectionMember.collection_id).where(CollectionMember.item_id == item.id)),
        ),
    )
    if visible is not None:
        query = query.where(visible)
    return [
        CollectionRef(id=id_, title=title)
        for id_, title in await session.execute(query.order_by(MediaItem.title, MediaItem.id))
    ]


async def set_memberships(session: AsyncSession, item: MediaItem, choices: list[CollectionRef]) -> None:
    if item.kind == "collection":
        raise ValueError("Nested collections are not supported")
    ids = {c.id for c in choices if c.id is not None}
    if ids:
        found = set(
            await session.scalars(select(MediaItem.id).where(MediaItem.kind == "collection", MediaItem.id.in_(ids)))
        )
        if found != ids:
            raise ValueError("Unknown collection")
    names: dict[str, str] = {}
    for c in choices:
        if c.id is None:
            names.setdefault(c.title.strip().casefold(), c.title.strip())
    if names:
        if "" in names or any(len(name) > 100 for name in names.values()):
            raise ValueError("Invalid collection title")
        # The revision update has already acquired SQLite's write lock.
        existing: dict[str, int] = {}
        for row in await session.execute(
            select(MediaItem.id, MediaItem.title).where(MediaItem.kind == "collection").order_by(MediaItem.id)
        ):
            existing.setdefault(row.title.strip().casefold(), row.id)
        for key, title in names.items():
            if key in existing:
                ids.add(existing[key])
            else:
                collection = MediaItem(
                    kind="collection",
                    title=title,
                    metadata_locale=item.metadata_locale,
                    metadata_status="ready",
                    hierarchy_complete=True,
                )
                session.add(collection)
                await session.flush()
                ids.add(collection.id)
    if item.collection_id not in ids:
        item.collection_id = None
    await session.execute(delete(CollectionMember).where(CollectionMember.item_id == item.id))
    session.add_all(CollectionMember(collection_id=id_, item_id=item.id) for id_ in ids if id_ != item.collection_id)
    await session.flush()


async def transfer_memberships(session: AsyncSession, source: MediaItem, target: MediaItem) -> None:
    """Preserve explicit selections when identity reconciliation deletes a duplicate."""
    rows = list(
        await session.scalars(select(CollectionMember).where(CollectionMember.item_id.in_([source.id, target.id])))
    )
    own = {row.collection_id for row in rows if row.item_id == target.id}
    for row in rows:
        if row.item_id == source.id and row.collection_id not in own:
            row.item_id = target.id
    if "collections" in source.locked_fields and "collections" not in target.locked_fields:
        target.locked_fields = [*target.locked_fields, "collections"]
    await session.flush()
