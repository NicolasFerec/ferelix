"""Personal watchlist titles that survive library scans and file replacements."""

from pydantic import BaseModel
from sqlalchemy import Integer, and_, cast, delete, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MediaItem
from app.models.metadata import ItemCardSchema
from app.models.watchlist import FollowedTitle
from app.services.item_catalogue import item_cards, playable_title_filter, visible_item_filter
from app.services.reader_discovery import RemoteKind, remote_detail


class FollowedCard(BaseModel):
    kind: RemoteKind
    tmdb_id: int
    title: str
    year: int | None
    poster: str | None
    item_id: int | None
    item: ItemCardSchema | None = None
    new_arrival: bool


class FollowedPage(BaseModel):
    titles: list[FollowedCard]
    arrivals: int
    has_more: bool


async def follow(session: AsyncSession, user_id: int, kind: RemoteKind, tmdb_id: int, language: str) -> bool:
    detail = await remote_detail(kind, tmdb_id, language)
    await session.execute(
        insert(FollowedTitle)
        .values(
            user_id=user_id,
            kind=kind,
            tmdb_id=tmdb_id,
            title=detail.title,
            year=detail.year,
            release_date=detail.release_date,
            poster=detail.poster_url,
        )
        .on_conflict_do_nothing()
    )
    await session.commit()
    return True


async def unfollow(session: AsyncSession, user_id: int, kind: RemoteKind, tmdb_id: int) -> bool:
    await session.execute(
        delete(FollowedTitle).where(
            FollowedTitle.user_id == user_id, FollowedTitle.kind == kind, FollowedTitle.tmdb_id == tmdb_id
        )
    )
    await session.commit()
    return False


async def acknowledge(session: AsyncSession, user_id: int, kind: RemoteKind, tmdb_id: int) -> None:
    await session.execute(
        update(FollowedTitle)
        .where(FollowedTitle.user_id == user_id, FollowedTitle.kind == kind, FollowedTitle.tmdb_id == tmdb_id)
        .values(seen=True)
    )
    await session.commit()


async def followed_page(
    session: AsyncSession, user_id: int, skip: int, limit: int, *, available_only: bool = False
) -> FollowedPage:
    # No provider requests or scan-time fan-out. Resolve visible files at read time.
    saved = FollowedTitle
    check = select(saved.tmdb_id).where(saved.user_id == user_id)
    if not limit:
        check = check.where(saved.seen.is_(False))
    if await session.scalar(check.limit(1)) is None:
        return FollowedPage(titles=[], arrivals=0, has_more=False)
    matches = followed_matches(user_id, unseen_only=not limit)
    if not limit:
        count = await session.scalar(select(func.count()).select_from(matches))
        return FollowedPage(titles=[], arrivals=count or 0, has_more=bool(count))
    fresh = and_(matches.c.item_id.is_not(None), saved.seen.is_(False))
    query = (
        select(saved, matches.c.item_id, func.sum(cast(fresh, Integer)).over().label("arrivals"))
        .join(
            matches, and_(saved.kind == matches.c.kind, saved.tmdb_id == matches.c.tmdb_id), isouter=not available_only
        )
        .where(saved.user_id == user_id)
        .order_by(fresh.desc(), saved.created_at.desc(), saved.kind, saved.tmdb_id)
        .offset(skip)
        .limit(limit + 1)
    )
    rows = (await session.execute(query)).all()
    ids = [item_id for _, item_id, _ in rows[:limit] if item_id is not None]
    cards = {card.id: card for card in await item_cards(session, user_id, ids)}
    return FollowedPage(
        arrivals=rows[0].arrivals if rows else 0,
        has_more=len(rows) > limit,
        titles=[
            FollowedCard(
                kind="movie" if row.kind == "movie" else "series",
                tmdb_id=row.tmdb_id,
                title=row.title,
                year=row.year,
                poster=row.poster,
                item_id=item_id,
                item=cards.get(item_id) if item_id is not None else None,
                new_arrival=item_id is not None and not row.seen,
            )
            for row, item_id, _ in rows[:limit]
        ],
    )


def followed_matches(user_id: int, *, unseen_only: bool = False):
    saved = FollowedTitle
    # Resolve TMDB keys before doing visibility or file checks on a large library.
    candidates = (
        select(MediaItem.id.label("id"), saved.kind, saved.tmdb_id)
        .select_from(MediaItem)
        .join(
            saved,
            and_(
                saved.kind == MediaItem.kind,
                saved.user_id == user_id,
                saved.tmdb_id == MediaItem.provider_ids["tmdb"].as_string(),
            ),
        )
        .where(MediaItem.kind.in_(("movie", "series")))
    )
    if unseen_only:
        candidates = candidates.where(saved.seen.is_(False))
    keys = candidates.cte("followed_matches").prefix_with("MATERIALIZED", dialect="sqlite")
    # Group duplicate editions before pagination. A series needs at least one visible episode.
    return (
        select(keys.c.kind, keys.c.tmdb_id, func.min(MediaItem.id).label("item_id"))
        .select_from(keys)
        .join(MediaItem, MediaItem.id == keys.c.id)
        .where(visible_item_filter(), playable_title_filter())
        .group_by(keys.c.kind, keys.c.tmdb_id)
        .subquery()
    )
