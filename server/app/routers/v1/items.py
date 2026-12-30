"""Logical catalogue, including seasons and episodes without local files."""

from datetime import date
from typing import Annotated, Literal, TypeIs, get_args

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import ConfigDict, Field
from sqlalchemy import Integer, Select, String, case, cast, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.database import get_session
from app.dependencies import get_current_active_user
from app.models import Artwork, Library, MediaItem, MediaItemFile, RecommendationRow, User
from app.models.metadata import ItemCardSchema, ItemDetailSchema, ItemKind
from app.services import shelf_cache
from app.services.catalogue import legacy_titles
from app.services.catalogue_filters import (
    CatalogueFacet,
    CatalogueFilters,
    LibrarySort,
    catalogue_order,
    credit_name,
    credit_role,
    credit_rows,
    genre_name,
    genre_rows,
    letter,
    release_year,
    track_technologies,
)
from app.services.collections import member_filter
from app.services.item_catalogue import (
    CollectionSort,
    add_series_previews,
    collection_metric,
    get_item_detail,
    item_cards,
    playable_title_filter,
    require_item,
    visible_item_filter,
)
from app.services.metadata import ProviderUnavailable
from app.services.metadata.engine import load_portrait
from app.services.metadata.portraits import portrait_key, portrait_source
from app.services.poster_cards import resolve_artwork
from app.services.remote_members import member_card
from app.services.titles import display_title_sql, sort_title_sql

router = APIRouter(prefix="/api/v1/items", tags=["items"])
Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(get_current_active_user)]


class BrowseQuery(CatalogueFilters):
    row_id: int | None = Field(default=None, gt=0)

    def ranking_key(self, session: AsyncSession) -> tuple | None:
        # Row access must be checked on each request. Advanced rules can be personal.
        if self.row_id or self.advanced or self.watched is not None:
            return None
        return (session.get_bind(), self.model_dump_json(exclude={"seed"}))

    async def row_titles(self, session: AsyncSession, library_id: int | None):
        result = (
            await session.execute(
                select(RecommendationRow, Library)
                .join(Library, RecommendationRow.library_id == Library.id)
                .where(
                    RecommendationRow.id == self.row_id,
                    Library.id == library_id,
                    Library.enabled,
                    or_(RecommendationRow.visible_on_homepage, RecommendationRow.visible_on_recommend),
                )
            )
        ).one_or_none()
        if result is None or "catalogue" in result[0].filter_criteria:
            raise HTTPException(404, "Row not found")
        return legacy_titles(*result).subquery()


class AlphabetQuery(BrowseQuery):
    model_config = ConfigDict(extra="ignore")
    library_id: int
    kind: Literal["movie", "series", "collection"]


@router.get("/genres")
async def library_genres(
    session: Session, user: CurrentUser, library_id: int, kind: Literal["movie", "series"]
) -> list[str]:
    query = (
        select(genre_name)
        .select_from(MediaItem)
        .join(genre_rows, true())
        .where(
            visible_item_filter(library_id),
            playable_title_filter(library_id),
            MediaItem.kind == kind,
            genre_name.is_not(None),
        )
        .distinct()
        .order_by(genre_name)
    )
    return list(await session.scalars(query))


@router.get("/filter-values")
async def library_filter_values(
    session: Session,
    user: CurrentUser,
    library_id: int,
    kind: Literal["movie", "series"],
    field: CatalogueFacet,
    q: Annotated[str, Query(max_length=250)] = "",
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 51,
) -> list[str]:
    """Search the current local catalogue only, independent of external providers."""
    scope = (visible_item_filter(library_id), playable_title_filter(library_id), MediaItem.kind == kind)
    if field in ("year", "decade"):
        value = release_year if field == "year" else release_year - release_year % 10
        query = select(cast(value, String).label("name")).where(*scope, release_year.between(10, 9999))
    elif field == "technology":
        tags = track_technologies(library_id)
        query = select(tags.c.name).join(MediaItem, MediaItem.id == tags.c.title_id).where(*scope)
    elif field == "genre":
        query = select(genre_name.label("name")).select_from(MediaItem).join(genre_rows, true()).where(*scope)
    else:
        query = (
            select(credit_name.label("name"))
            .select_from(MediaItem)
            .join(credit_rows, true())
            .where(*scope, credit_role(field))
        )
    values = query.distinct().subquery()
    name = values.c.name
    key = func.ferelix_search_key(name)
    result = select(name).where(func.typeof(name) == "text", func.trim(name) != "")
    if q.strip():
        result = result.where(func.instr(key, func.ferelix_search_key(q.strip())) > 0)
    result = result.order_by(cast(name, Integer).desc()) if field in ("year", "decade") else result.order_by(key, name)
    return list(await session.scalars(result.offset(skip).limit(limit)))


@router.get("/alphabet")
async def library_alphabet(
    session: Session, user: CurrentUser, params: Annotated[AlphabetQuery, Query()]
) -> dict[str, int]:
    generation = shelf_cache.revision(session.sync_session)
    key = params.ranking_key(session) if generation is not None else None
    if key is not None and (cached := shelf_cache.alphabets.get(key)) is not None:
        return cached.copy()
    query = (
        select(letter, func.count())
        .where(
            visible_item_filter(params.library_id),
            MediaItem.kind == params.kind,
            *params.conditions(user.id, params.library_id),
        )
        .group_by(letter)
    )
    if params.row_id:
        titles = await params.row_titles(session, params.library_id)
        query = query.join(titles, titles.c.id == MediaItem.id)
    rows = await session.execute(query)
    counts = dict(rows.tuples().all())
    if key is not None:
        shelf_cache.alphabets.put(key, counts.copy(), generation)
    return counts


def _is_library_sort(sort: LibrarySort | CollectionSort) -> TypeIs[LibrarySort]:
    return sort in get_args(LibrarySort)


class ItemQuery(BrowseQuery):
    model_config = ConfigDict(extra="ignore")
    library_id: int | None = None
    kind: ItemKind | None = None
    parent_id: int | None = None
    collection_id: int | None = None
    q: str | None = Field(default=None, max_length=200)
    seed: int = Field(default=0, ge=0, le=4294967295)
    sort: LibrarySort | CollectionSort | Literal["row", "row_reverse"] | None = None
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=48, ge=1, le=100)


@router.get("", response_model=list[ItemCardSchema])
async def list_items(
    session: Session, user: CurrentUser, params: Annotated[ItemQuery, Query()]
) -> list[ItemCardSchema]:
    library_id, kind, parent_id, collection_id = params.library_id, params.kind, params.parent_id, params.collection_id
    q, sort = params.q, params.sort
    query = select(MediaItem.id).where(visible_item_filter(library_id), *params.conditions(user.id, params.library_id))
    for column, value in (
        (MediaItem.kind, kind),
        (MediaItem.parent_id, parent_id),
    ):
        if value is not None:
            query = query.where(column == value)
    if q is not None:
        term = q.strip()
        if not term:
            return []
        query = query.where(
            or_(
                display_title_sql.icontains(term, autoescape=True),
                MediaItem.original_title.icontains(term, autoescape=True),
                cast(MediaItem.aliases, String).icontains(term, autoescape=True),
            )
        )
        query = query.order_by(
            case(
                (func.lower(display_title_sql) == term.lower(), 0),
                (display_title_sql.istartswith(term, autoescape=True), 1),
                else_=2,
            ),
            func.length(display_title_sql),
        )
    elif kind is None and parent_id is None and collection_id is None:
        query = query.where(MediaItem.kind.in_(("movie", "series")))
    if collection_id is not None:
        query = query.where(member_filter(collection_id)).order_by(MediaItem.release_date.asc().nullslast())
    metric = None
    titles = None
    if params.row_id:
        titles = await params.row_titles(session, library_id)
        query = query.join(titles, titles.c.id == MediaItem.id)
    if sort in ("row", "row_reverse"):
        if titles is None:
            raise HTTPException(422, "Row order requires a row")
        position = titles.c.position
        query = query.order_by(position.asc() if sort == "row" else position.desc(), MediaItem.id)
    elif sort is None:
        query = query.order_by(
            MediaItem.season_number.asc().nullslast(),
            MediaItem.episode_number.asc().nullslast(),
            sort_title_sql,
        )
        query = query.order_by(MediaItem.id)
    elif _is_library_sort(sort):
        query, metric, order_by = catalogue_order(query, sort, library_id, user.id, params.seed)
        query = query.order_by(*order_by)
        if sort in ("score", "score_asc"):
            metric = None  # The card already carries the TMDB score.
    else:
        if kind != "collection":
            raise HTTPException(422, "This sort requires collections")
        metrics = collection_metric(sort, user.id)
        metric = metrics.c.metric
        if sort in ("count", "count_asc"):
            metric = func.coalesce(metric, 0)
        order = metric.asc() if sort.endswith("_asc") else metric.desc()
        _, _, fallback = catalogue_order(query, "title", library_id, user.id)
        query = query.outerjoin(metrics, metrics.c.collection_id == MediaItem.id).order_by(order.nullslast(), *fallback)
    return await _list_page(session, user.id, params, query, metric)


async def _list_page(
    session: AsyncSession, user_id: int, params: ItemQuery, query: Select[int], metric
) -> list[ItemCardSchema]:
    container = await _remote_container(session, user_id, params)
    if container:
        return await _member_page(session, user_id, container, query, params.skip, params.limit)
    query = query.offset(params.skip).limit(params.limit)
    if metric is None and not params.q and params.sort in (None, "title", "title_desc", "score", "score_asc"):
        generation = shelf_cache.revision(session.sync_session)
        key = params.ranking_key(session) if generation is not None else None
        if key is not None:
            ids = shelf_cache.pages.get(key)
            if ids is None:
                ids = tuple(await session.scalars(query))
                shelf_cache.pages.put(key, ids, generation)
            return await item_cards(session, user_id, ids)
    return await _page_cards(session, user_id, query, metric, duration=params.sort in ("duration", "duration_asc"))


async def _remote_container(session: AsyncSession, user_id: int, params: ItemQuery) -> MediaItem | None:
    if params.sort or params.q or params.row_id or not (params.parent_id or params.collection_id):
        return None
    if list(params.conditions(user_id, params.library_id)):
        return None
    if params.parent_id and not params.collection_id and params.kind in (None, "episode"):
        kind = "season"
    elif params.collection_id and not params.parent_id and params.kind in (None, "movie"):
        kind = "collection"
    else:
        return None
    return await session.scalar(
        select(MediaItem).where(
            MediaItem.id == (params.parent_id or params.collection_id),
            MediaItem.kind == kind,
            MediaItem.provider_data["remote_members"][0].as_string().is_not(None),
            visible_item_filter(params.library_id),
        )
    )


async def _member_page(
    session: AsyncSession, user_id: int, parent: MediaItem, query: Select[int], skip: int, limit: int
) -> list[ItemCardSchema]:
    """Merge ordering keys first so only the requested local cards need hydration."""
    movies = parent.kind == "collection"
    order = MediaItem.release_date if movies else MediaItem.episode_number
    rows = (await session.execute(query.add_columns(order))).all()
    occupied = {value for _, value in rows}
    keys = [(key, value) for key, value in rows]
    remote = {}
    for entry in parent.provider_data["remote_members"]:
        if not movies and entry["episode_number"] in occupied:
            continue
        key = -int(entry["provider_ids"]["tmdb"]) if movies else -(entry["episode_number"] + 1)
        remote[key] = entry
        value = date.fromisoformat(entry["release_date"]) if entry["release_date"] else None
        keys.append((key, value if movies else entry["episode_number"]))
    keys.sort(key=lambda pair: (pair[1] is None, pair[1]))
    page = [key for key, _ in keys[skip : skip + limit]]
    cards = {card.id: card for card in await item_cards(session, user_id, [key for key in page if key > 0])}
    return [member_card(parent, remote[key]) if key < 0 else cards[key] for key in page if key < 0 or key in cards]


@router.get("/{season_id}/episodes/{number}")
async def season_episode(season_id: int, number: int, session: Session, user: CurrentUser) -> ItemDetailSchema:
    season = await require_item(session, season_id)
    if season.kind != "season":
        raise HTTPException(404, "Season not found")
    local = await session.scalar(
        select(MediaItem.id).where(
            MediaItem.parent_id == season_id,
            MediaItem.kind == "episode",
            MediaItem.episode_number == number,
            visible_item_filter(),
        )
    )
    if local is not None:
        return await get_item_detail(session, user.id, local)
    for entry in season.provider_data.get("remote_members", []):
        if entry["episode_number"] == number:
            card = member_card(season, entry)
            await add_series_previews(session, [card])
            return ItemDetailSchema(
                **card.model_dump(),
                metadata_locale=season.metadata_locale,
                overview=entry["overview"],
                provider_ids=entry["provider_ids"],
                backdrop_url=card.poster_url,
            )
    raise HTTPException(404, "Episode not found")


async def _page_cards(
    session: AsyncSession, user_id: int, query: Select[int], metric, *, duration: bool
) -> list[ItemCardSchema]:
    """Reuse the actual sort expression, including per-user aggregates, for the card caption."""
    if metric is None:
        return await item_cards(session, user_id, list(await session.scalars(query)))
    values = {row[0]: row[1] for row in await session.execute(query.add_columns(metric))}
    cards = await item_cards(session, user_id, list(values))
    for card in cards:
        if duration:
            card.duration_seconds = values[card.id]
        else:
            card.sort_value = values[card.id]
    return cards


@router.get("/for-file/{media_id}", response_model=ItemDetailSchema | None)
async def item_for_file(media_id: int, session: Session, user: CurrentUser) -> ItemDetailSchema | None:
    item_id = await session.scalar(
        select(MediaItem.id)
        .join(MediaItemFile, MediaItemFile.item_id == MediaItem.id)
        .where(MediaItemFile.media_file_id == media_id, visible_item_filter())
        .order_by(MediaItemFile.position, MediaItem.id)
        .limit(1)
    )
    return await get_item_detail(session, user.id, item_id) if item_id else None


@router.get("/{item_id}", response_model=ItemDetailSchema)
async def item_detail(item_id: int, session: Session, user: CurrentUser) -> ItemDetailSchema:
    return await get_item_detail(session, user.id, item_id)


@router.get("/{item_id}/images/{role}")
async def item_image(item_id: int, role: str, session: Session, _user: CurrentUser, card: bool = False) -> FileResponse:
    artwork = (
        await session.execute(
            select(Artwork.path, Artwork.sha256)
            .join(MediaItem, MediaItem.id == Artwork.item_id)
            .where(Artwork.item_id == item_id, Artwork.role == role, visible_item_filter())
        )
    ).one_or_none()
    if artwork is None:
        raise HTTPException(404, "Artwork not found")
    # Release the SQLite connection before waiting for disk, resizing or a slow client.
    await session.commit()
    result = await resolve_artwork(artwork.path, card and role == "poster")
    if result is None:
        raise HTTPException(404, "Artwork file is unavailable")
    path, resized = result
    digest = artwork.sha256 + ("-w300" if resized else "")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400", "ETag": f'"{digest}"'})


@router.get("/{item_id}/portraits/{key}")
async def item_portrait(item_id: int, key: str, session: Session, _user: CurrentUser) -> FileResponse:
    item = await require_item(session, item_id)
    for credit in item.credits:
        source = portrait_source(credit.get("portrait"))
        if source and portrait_key(source) == key:
            factory = async_sessionmaker(session.bind, expire_on_commit=False)
            await session.commit()
            try:
                path, digest = await load_portrait(source, factory)
            except ProviderUnavailable as error:
                raise HTTPException(503, "Portrait unavailable") from error
            return FileResponse(path, headers={"Cache-Control": "private, max-age=86400", "ETag": f'"{digest}"'})
    raise HTTPException(404, "Portrait not found")
