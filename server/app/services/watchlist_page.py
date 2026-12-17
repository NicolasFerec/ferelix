"""Sort saved files and followed titles together before paging each availability group."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import and_, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MediaCardSchema, MediaFile, MediaItem, MediaItemFile, WatchlistEntry
from app.models.watchlist import FollowedTitle
from app.services.catalogue import media_card, media_card_query, visible_media_filter
from app.services.followed_titles import FollowedCard, followed_matches
from app.services.item_catalogue import enrich_file_cards, item_cards
from app.services.titles import display_title_sql

type WatchlistSort = Literal["added", "added_asc", "release", "release_asc", "title", "title_desc"]


class SavedCard(BaseModel):
    added_at: datetime
    release_date: date | None
    card: MediaCardSchema | FollowedCard


class WatchlistPage(BaseModel):
    available: list[SavedCard]
    unavailable: list[SavedCard]
    has_more: bool


def _entries(user_id: int):
    matches = followed_matches(user_id)
    saved = FollowedTitle
    tracked = (
        select(
            matches.c.item_id.is_not(None).label("available"),
            saved.created_at.label("added"),
            func.coalesce(MediaItem.release_date, saved.release_date).label("released"),
            func.coalesce(display_title_sql, saved.title).label("title"),
            saved.kind,
            saved.tmdb_id.label("key"),
            matches.c.item_id,
            saved.year,
            saved.poster,
            saved.seen,
        )
        .select_from(saved)
        .outerjoin(matches, and_(saved.kind == matches.c.kind, saved.tmdb_id == matches.c.tmdb_id))
        .outerjoin(MediaItem, MediaItem.id == matches.c.item_id)
        .where(saved.user_id == user_id)
    )
    # Use the same primary link as enrich_file_cards for multi-episode files.
    primary = (
        select(MediaItemFile.item_id)
        .where(MediaItemFile.media_file_id == MediaFile.id)
        .order_by(MediaItemFile.position, MediaItemFile.item_id)
        .limit(1)
        .scalar_subquery()
    )
    files = (
        select(
            literal(True),
            WatchlistEntry.created_at,
            MediaItem.release_date,
            func.coalesce(display_title_sql, MediaFile.file_name),
            literal("file"),
            MediaFile.id,
            literal(None),
            literal(None),
            literal(None),
            literal(True),
        )
        .select_from(WatchlistEntry)
        .join(MediaFile, MediaFile.id == WatchlistEntry.media_file_id)
        .outerjoin(MediaItem, MediaItem.id == primary)
        .where(WatchlistEntry.user_id == user_id, visible_media_filter())
    )
    return union_all(tracked, files).subquery()


async def watchlist_page(
    session: AsyncSession, user_id: int, sort: WatchlistSort, skip: int, limit: int
) -> WatchlistPage:
    entries = _entries(user_id)
    c = entries.c
    title = func.ferelix_search_key(c.title)
    if sort.startswith("release"):
        # Older saved entries may only have a year. Keep unknown dates last in both directions.
        release = func.coalesce(func.strftime("%Y-%m-%d", c.released), func.cast(c.year, FollowedTitle.title.type))
        first = release.asc() if sort == "release_asc" else release.desc()
    elif sort.startswith("title"):
        first = title.asc() if sort == "title" else title.desc()
    else:
        first = c.added.asc() if sort == "added_asc" else c.added.desc()
    rank = func.row_number().over(partition_by=c.available, order_by=[first.nulls_last(), title, c.kind, c.key])
    ranked = select(entries, rank.label("pos")).subquery()
    rows = (
        await session.execute(
            select(ranked).where(ranked.c.pos.between(skip + 1, skip + limit + 1)).order_by(ranked.c.pos)
        )
    ).all()
    page = WatchlistPage(available=[], unavailable=[], has_more=any(row.pos > skip + limit for row in rows))
    rows = [row for row in rows if row.pos <= skip + limit]
    item_ids = [row.item_id for row in rows if row.item_id is not None]
    cards = {card.id: card for card in await item_cards(session, user_id, item_ids)} if item_ids else {}
    file_ids = [row.key for row in rows if row.kind == "file"]
    files = {}
    if file_ids:
        result = await session.execute(
            media_card_query(user_id).where(MediaFile.id.in_(file_ids), visible_media_filter())
        )
        enriched = await enrich_file_cards(session, user_id, [media_card(*row) for row in result])
        files = {file.id: file for file in enriched}
    for row in rows:
        if row.kind == "file":
            if row.key not in files:
                continue
            card = files[row.key]
        else:
            card = FollowedCard(
                kind=row.kind,
                tmdb_id=row.key,
                title=row.title,
                year=row.year,
                poster=row.poster,
                item_id=row.item_id,
                item=cards.get(row.item_id),
                new_arrival=row.available and not row.seen,
            )
        group = page.available if row.available else page.unavailable
        group.append(SavedCard(added_at=row.added, release_date=row.released, card=card))
    return page
