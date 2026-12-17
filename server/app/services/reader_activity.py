"""Private, paged projection of current viewing and rating signals."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import and_, func, literal, or_, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import MediaFile, MediaItem, MediaItemFile, MediaView, UserItemState
from app.models.metadata import ItemCardSchema, ItemRating
from app.services.catalogue import visible_media_filter
from app.services.item_catalogue import item_cards, visible_item_filter


class ReaderActivity(BaseModel):
    item: ItemCardSchema
    kind: Literal["rating", "partial", "watched"]
    date: datetime
    stars: float | None = None
    series_title: str | None = None


async def activity_page(session: AsyncSession, user_id: int, offset: int, limit: int) -> list[ReaderActivity]:
    # Only associate progress with the correct segment of a multi-episode file.
    link = MediaItemFile
    other = aliased(MediaItemFile)
    shared = (
        select(other.item_id).where(other.media_file_id == link.media_file_id, other.item_id != link.item_id).exists()
    )
    bounded = and_(link.start_seconds >= 0, link.end_seconds > link.start_seconds)
    position = MediaView.position_seconds
    partial = (
        select(link.item_id.label("item_id"), MediaView.last_viewed_at.label("at"))
        .join(MediaFile, MediaFile.id == link.media_file_id)
        .join(MediaView, MediaView.media_file_id == MediaFile.id)
        .where(
            MediaView.user_id == user_id,
            MediaView.resume_active.is_(True),
            visible_media_filter(),
            or_(
                and_(bounded, position > link.start_seconds + 10, position < link.end_seconds),
                and_(~shared, or_(link.start_seconds.is_(None), link.end_seconds.is_(None)), position > 10),
            ),
        )
    )
    watched = select(
        UserItemState.item_id, func.coalesce(UserItemState.last_activity_at, UserItemState.watched_at)
    ).where(UserItemState.user_id == user_id, UserItemState.watched.is_(True))
    views = union_all(partial, watched).subquery()
    events = union_all(
        select(views.c.item_id, func.max(views.c.at).label("at"), literal(None).label("stars")).group_by(
            views.c.item_id
        ),
        select(ItemRating.item_id, ItemRating.updated_at, ItemRating.stars).where(ItemRating.user_id == user_id),
    ).subquery()
    series = aliased(MediaItem)
    rows = (
        await session.execute(
            select(events, series.title)
            .join(MediaItem, MediaItem.id == events.c.item_id)
            .outerjoin(series, series.id == MediaItem.series_id)
            .where(visible_item_filter(), events.c.at.is_not(None))
            .order_by(events.c.at.desc(), events.c.item_id.desc(), events.c.stars.desc())
            .offset(offset)
            .limit(limit)
        )
    ).all()
    cards = {card.id: card for card in await item_cards(session, user_id, list(dict.fromkeys(r.item_id for r in rows)))}
    return [
        ReaderActivity(
            item=card,
            kind="rating"
            if row.stars is not None
            else "partial"
            if card.resume_active or not card.watched
            else "watched",
            stars=row.stars,
            date=row.at.replace(tzinfo=UTC),
            series_title=row.title,
        )
        for row in rows
        if (card := cards.get(row.item_id))
    ]
