"""Authenticated profile and discovery for all viewers, scoped to the current account."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_current_active_user
from app.models import User
from app.models.metadata import ItemRating, SeriesStatus
from app.models.watchlist import FollowedTitle
from app.services.favorites import TasteList, bump_revision, edit_favorites, favorites
from app.services.followed_titles import FollowedPage, acknowledge, follow, followed_page, unfollow
from app.services.item_catalogue import require_item
from app.services.reader_activity import ReaderActivity, activity_page
from app.services.reader_discovery import (
    DiscoveryResults,
    PersonDetail,
    RemoteDetail,
    RemoteKind,
    TasteKind,
    TitleSearch,
    find_titles,
    person_detail,
    remote_detail,
    search_discovery,
    series_statuses,
)
from app.services.viewing import utcnow
from app.services.watchlist_page import WatchlistPage, WatchlistSort, watchlist_page

router = APIRouter(prefix="/api/v1", tags=["reader"])
Viewer = Annotated[User, Depends(get_current_active_user)]
Session = Annotated[AsyncSession, Depends(get_session)]
Locale = Annotated[str, Query(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]


class RatingInput(BaseModel):
    stars: int | None = Field(ge=1, le=5, strict=True)


@router.put("/profile/ratings/{item_id}")
async def rate_item(item_id: int, body: RatingInput, user: Viewer, session: Session) -> RatingInput:
    item = await require_item(session, item_id)
    if body.stars is None:
        await session.execute(delete(ItemRating).where(ItemRating.user_id == user.id, ItemRating.item_id == item_id))
    else:
        values = {"stars": body.stars, "updated_at": utcnow(), "favorite_hidden": False}
        stmt = insert(ItemRating).values(user_id=user.id, item_id=item_id, **values)
        await session.execute(stmt.on_conflict_do_update(index_elements=["user_id", "item_id"], set_=values))
    if item.kind in ("movie", "series"):
        await bump_revision(session, user.id)
    await session.commit()
    return body


@router.get("/profile/activity")
async def activity(
    user: Viewer,
    session: Session,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[ReaderActivity]:
    return await activity_page(session, user.id, offset, limit)


@router.get("/profile/tastes")
async def get_tastes(user: Viewer, session: Session) -> TasteList:
    return await favorites(session, user.id)


@router.put("/profile/tastes")
async def save_tastes(body: TasteList, user: Viewer, session: Session) -> TasteList:
    return await edit_favorites(session, user.id, body)


@router.get("/profile/search")
async def search_tastes(
    user: Viewer,
    session: Session,
    q: Annotated[str, Query(max_length=120)] = "",
    language: Locale = "en",
    page: Annotated[int, Query(ge=1, le=500)] = 1,
    kind: TasteKind = "all",
) -> TitleSearch:
    return await find_titles(session, q, language, page, kind)


@router.get("/discovery/search")
async def discovery_search(
    user: Viewer,
    session: Session,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    language: Locale = "en",
    page: Annotated[int, Query(ge=1, le=500)] = 1,
) -> DiscoveryResults:
    return await search_discovery(session, q, language, page)


@router.get("/people/{person_id}")
async def person(person_id: int, user: Viewer, session: Session, language: Locale = "en") -> PersonDetail:
    return await person_detail(session, user.id, person_id, language)


@router.get("/discovery/series-status")
async def discovery_series_status(
    ids: Annotated[list[Annotated[int, Field(gt=0, lt=2**63)]], Query(min_length=1, max_length=8)],
    _user: Viewer,
) -> dict[str, SeriesStatus]:
    return await series_statuses(ids)


@router.get("/discovery/{kind}/{tmdb_id}")
async def discovery_detail(
    kind: RemoteKind, tmdb_id: int, user: Viewer, session: Session, language: Locale = "en"
) -> RemoteDetail:
    detail = await remote_detail(kind, tmdb_id, language)
    detail.in_watchlist = await session.get(FollowedTitle, (user.id, kind, tmdb_id)) is not None
    return detail


@router.get("/users/me/followed")
async def list_followed(
    user: Viewer,
    session: Session,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=0, le=49)] = 24,
    available_only: bool = False,
) -> FollowedPage:
    return await followed_page(session, user.id, skip, limit, available_only=available_only)


@router.put("/users/me/followed/{kind}/{tmdb_id}")
async def save_followed(
    kind: RemoteKind, tmdb_id: int, user: Viewer, session: Session, language: Locale = "en"
) -> bool:
    return await follow(session, user.id, kind, tmdb_id, language)


@router.delete("/users/me/followed/{kind}/{tmdb_id}")
async def remove_followed(kind: RemoteKind, tmdb_id: int, user: Viewer, session: Session) -> bool:
    return await unfollow(session, user.id, kind, tmdb_id)


@router.put("/users/me/followed/{kind}/{tmdb_id}/seen")
async def seen_followed(kind: RemoteKind, tmdb_id: int, user: Viewer, session: Session) -> None:
    await acknowledge(session, user.id, kind, tmdb_id)


@router.get("/users/me/watchlist-page")
async def get_watchlist_page(
    user: Viewer,
    session: Session,
    sort: WatchlistSort = "added",
    skip: Annotated[int, Query(ge=0, le=48000000)] = 0,
    limit: Annotated[int, Query(ge=1, le=48)] = 48,
) -> WatchlistPage:
    return await watchlist_page(session, user.id, sort, skip, limit)
