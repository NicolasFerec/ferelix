"""Combine explicit preferences with high ratings without copying inferred tastes into the manual list."""

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.metadata import Artwork, ItemRating, MediaItem, ReaderTastes
from app.services.item_catalogue import artwork_url, visible_item_filter
from app.services.reader_discovery import TasteTitle, title_key
from app.services.titles import display_title_sql

FAVORITE_THRESHOLD = 4.5


class TasteList(BaseModel):
    revision: int = Field(ge=0)
    titles: list[TasteTitle]


async def bump_revision(session: AsyncSession, user_id: int, expected: int | None = None) -> int:
    # Claim the revision before reading the manual and automatic sources so a
    # stale modal cannot silently hide a favorite added on a different device.
    stmt = insert(ReaderTastes).values(user_id=user_id, revision=1, titles=[])
    revision = await session.scalar(
        stmt.on_conflict_do_update(
            index_elements=["user_id"],
            set_={"revision": ReaderTastes.revision + 1},
            where=ReaderTastes.revision == expected if expected is not None else None,
        ).returning(ReaderTastes.revision)
    )
    if revision is None or (expected is not None and revision != expected + 1):
        raise HTTPException(409, "Preferences changed")
    return revision


async def _rated_titles(session: AsyncSession, user_id: int) -> dict[int, TasteTitle]:
    rows = await session.execute(
        select(
            MediaItem.id,
            MediaItem.kind,
            display_title_sql.label("title"),
            MediaItem.release_date,
            MediaItem.provider_ids["tmdb"].as_string().label("tmdb"),
            Artwork,
        )
        .select_from(ItemRating)
        .join(MediaItem, MediaItem.id == ItemRating.item_id)
        .outerjoin(Artwork, and_(Artwork.item_id == MediaItem.id, Artwork.role == "poster"))
        .where(
            ItemRating.user_id == user_id,
            ItemRating.stars >= FAVORITE_THRESHOLD,
            ItemRating.favorite_hidden.is_(False),
            MediaItem.kind.in_(["movie", "series"]),
            visible_item_filter(),
        )
        .order_by(ItemRating.updated_at.desc(), MediaItem.id)
    )
    return {
        row.id: TasteTitle(
            key=title_key(row.kind, row.tmdb, row.id),
            title=row.title[:500],
            year=row.release_date.year if row.release_date else None,
            poster=artwork_url(row.Artwork) if row.Artwork else None,
        )
        for row in rows
        if row.title
    }


async def favorites(session: AsyncSession, user_id: int) -> TasteList:
    saved = await session.get(ReaderTastes, user_id, populate_existing=True)
    titles = {row["key"]: TasteTitle.model_validate(row) for row in saved.titles} if saved else {}
    for title in (await _rated_titles(session, user_id)).values():
        titles.setdefault(title.key, title)
    return TasteList(revision=saved.revision if saved else 0, titles=list(titles.values()))


async def edit_favorites(session: AsyncSession, user_id: int, body: TasteList) -> TasteList:
    selected = {title.key for title in body.titles}
    if len(selected) != len(body.titles):
        raise HTTPException(422, "Duplicate title")
    await bump_revision(session, user_id, body.revision)
    saved = await session.get_one(ReaderTastes, user_id, populate_existing=True)
    manual = {title["key"] for title in saved.titles}
    rated = await _rated_titles(session, user_id)
    automatic = {title.key for title in rated.values()} - manual
    # Saving unrelated edits must not turn every high rating into a permanent favorite.
    saved.titles = [title.model_dump() for title in body.titles if title.key not in automatic]
    hidden = [item_id for item_id, title in rated.items() if title.key not in selected]
    if hidden:
        await session.execute(
            update(ItemRating)
            .where(ItemRating.user_id == user_id, ItemRating.item_id.in_(hidden))
            .values(favorite_hidden=True)
        )
    await session.commit()
    return await favorites(session, user_id)
