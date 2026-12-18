"""Public TMDB biographies and filmographies enriched with visible local titles."""

import asyncio
from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.metadata import ItemCardSchema, MediaItem, SeriesStatus, TrailerSchema
from app.services.item_catalogue import (
    current_series_status,
    item_cards,
    playable_title_filter,
    stored_series_status,
    visible_item_filter,
)
from app.services.metadata.http import CachedHTTP
from app.services.metadata.providers import TMDB, image_url, tmdb_proposal
from app.services.metadata.trailers import resolve_trailers
from app.services.metadata.types import ProviderUnavailable, parse_date
from app.services.titles import clean_title, display_title, display_title_sql

type TasteKind = Literal["all", "movie", "series"]


class TasteTitle(BaseModel):
    key: str = Field(pattern=r"^(tmdb|local):(movie|series):[1-9][0-9]{0,17}$")
    title: str = Field(min_length=1, max_length=500)
    year: int | None = Field(default=None, ge=1, le=9999)
    poster: str | None = Field(
        default=None,
        pattern=r"^(?:/api/v1/items/[0-9]+/images/poster\?v=[a-fA-F0-9]{1,64}|https://image\.tmdb\.org/t/p/w185/[a-zA-Z0-9_.-]{1,120})$",
    )


class TitleSearch(BaseModel):
    has_more: bool = False
    titles: list[TasteTitle]
    offline: bool


type CreditGroup = Literal["cast", "crew"]


# TMDB documentary, news, reality and talk shows.
_EXCLUDED_FILMOGRAPHY_GENRES = {99, 10763, 10764, 10767}


class Work(TasteTitle):
    series_status: SeriesStatus | None = None
    available_only: bool = False
    tmdb_score: float | None = Field(default=None, gt=0, le=10)
    credits: dict[CreditGroup, list[str]] = Field(default_factory=dict)
    roles: list[str] = Field(default_factory=list)
    item_id: int | None = None

    def add_credit(self, group: CreditGroup, role: str | None) -> None:
        labels = self.credits.setdefault(group, [])
        if role and role not in labels:
            labels.append(role)
        if role and role not in self.roles:
            self.roles.append(role)


type PersonGender = Literal["female", "male", "nonbinary"]
_TMDB_GENDER: dict[int, PersonGender] = {1: "female", 2: "male", 3: "nonbinary"}


class PersonDetail(BaseModel):
    name: str
    known_for_department: str | None = None
    gender: PersonGender | None = None
    biography: str | None = None
    birthday: str | None = None
    deathday: str | None = None
    birthplace: str | None = None
    portrait: str | None = None
    available: list[ItemCardSchema]
    works: list[Work]
    offline: bool


def _work(row: dict[str, Any]) -> Work | None:
    kind = {"movie": "movie", "tv": "series"}.get(str(row.get("media_type")))
    title = display_title(row.get("title") or row.get("name"), row.get("original_title") or row.get("original_name"))
    identifier = row.get("id")
    if not kind or type(identifier) is not int or identifier <= 0 or not title or row.get("adult"):
        return None
    date = parse_date(row.get("release_date") or row.get("first_air_date"))
    score = row.get("vote_average")
    return Work(
        available_only=bool(_EXCLUDED_FILMOGRAPHY_GENRES.intersection(row.get("genre_ids") or [])),
        tmdb_score=score
        if isinstance(score, (float, int))
        and not isinstance(score, bool)
        and 0 < score <= 10
        and row.get("vote_count") != 0
        else None,
        key=f"tmdb:{kind}:{identifier}",
        title=title[:500],
        year=date.year if date else None,
        poster=image_url(row.get("poster_path"), size="w185"),
    )


class SearchPerson(BaseModel):
    kind: Literal["person"]
    id: int
    name: str
    portrait: str | None


class SearchTitle(BaseModel):
    id: int
    kind: Literal["movie", "series"]
    title: str
    year: int | None
    poster: str | None
    tmdb_score: float | None


class DiscoveryResults(BaseModel):
    results: list[SearchTitle | SearchPerson] = Field(default_factory=list)
    has_more: bool = False
    offline: bool = False


async def search_discovery(session: AsyncSession, query: str, language: str, page: int) -> DiscoveryResults:
    if not query.strip():
        return DiscoveryResults()
    try:
        data = await TMDB(CachedHTTP()).get(
            "search/multi", query=query.strip(), language=language, page=page, include_adult="false"
        )
    except ProviderUnavailable:
        return DiscoveryResults(offline=True)

    response = DiscoveryResults(has_more=page < min(data.get("total_pages", 1), 500))
    hits: dict[str, SearchTitle | SearchPerson] = {}
    for row in data.get("results", []):
        identifier = row.get("id")
        if row.get("adult") or type(identifier) is not int or not 0 < identifier < 2**53:
            continue
        if row.get("media_type") == "person" and row.get("name"):
            hits[f"person:{identifier}"] = SearchPerson(
                kind="person", id=identifier, name=row["name"], portrait=image_url(row.get("profile_path"), size="w342")
            )
        elif (work := _work(row)) and not work.available_only:
            hits[work.key] = SearchTitle(
                id=identifier,
                kind="movie" if row["media_type"] == "movie" else "series",
                title=work.title,
                year=work.year,
                poster=image_url(row.get("poster_path"), size="w342"),
                tmdb_score=work.tmdb_score,
            )

    if ids := [str(hit.id) for hit in hits.values() if hit.kind != "person"]:
        # Match across the entire visible catalogue, independently of local paging.
        tmdb = MediaItem.provider_ids["tmdb"].as_string()
        matches = await session.execute(
            select(MediaItem.kind, tmdb).where(
                MediaItem.kind.in_(("movie", "series")),
                tmdb.in_(ids),
                visible_item_filter(),
                playable_title_filter(),
            )
        )
        for kind, identifier in matches:
            hits.pop(f"tmdb:{kind}:{identifier}", None)
    response.results = list(hits.values())
    return response


async def find_titles(
    session: AsyncSession, query: str, language: str, page: int = 1, kind: TasteKind = "all"
) -> TitleSearch:
    query = query.strip()
    today = datetime.now(UTC).date()
    if query and len(query) < 2:
        return TitleSearch(titles=[], offline=False)
    offline = False
    media_type = {"movie": "movie", "series": "tv", "all": None}[kind]
    provider = TMDB(CachedHTTP())
    try:
        if query:
            data = await provider.get(
                f"search/{media_type or 'multi'}", query=query, language=language, include_adult="false", page=page
            )
        else:
            data = await provider.get(f"trending/{media_type or 'all'}/day", language=language, page=page)
    except ProviderUnavailable:
        offline, data = True, {}

    titles: dict[str, TasteTitle] = {}
    more = page < min(data.get("total_pages", 1), 500)
    if query or offline:
        local = select(
            MediaItem.id,
            MediaItem.kind,
            display_title_sql.label("title"),
            MediaItem.release_date,
            MediaItem.provider_ids["tmdb"].as_string().label("tmdb"),
        ).where(
            MediaItem.kind.in_(["movie", "series"] if kind == "all" else [kind]),
            visible_item_filter(),
            MediaItem.release_date <= today,
        )
        if query:
            local = local.where(
                or_(
                    MediaItem.title.icontains(query, autoescape=True),
                    MediaItem.original_title.icontains(query, autoescape=True),
                )
            ).order_by(func.length(MediaItem.title))
        local = local.order_by(MediaItem.release_date.desc(), MediaItem.id)
        rows = (await session.execute(local.offset((page - 1) * 20).limit(21))).all()
        more = more or (len(rows) > 20 and page < 500)
        for row in rows[:20]:
            key = title_key(row.kind, row.tmdb, row.id)
            if row.title:
                titles[key] = TasteTitle(key=key, title=row.title[:500], year=row.release_date.year)

    for result in data.get("results", []):
        # TMDB omits media_type on single-type searches.
        if media_type:
            if result.get("media_type", media_type) != media_type:
                continue
            result = {**result, "media_type": media_type}
        date_field = "release_date" if result.get("media_type") == "movie" else "first_air_date"
        released = parse_date(result.get(date_field))
        if released and released <= today and (work := _work(result)):
            titles[work.key] = TasteTitle.model_validate(work.model_dump())
    return TitleSearch(titles=list(titles.values()), offline=offline, has_more=more)


def title_key(kind: str, tmdb: str | None, item_id: int) -> str:
    if tmdb and str(tmdb).isdecimal() and not str(tmdb).startswith("0"):
        return f"tmdb:{kind}:{tmdb}"
    return f"local:{kind}:{item_id}"


def _filmography(credits: dict[str, Any]) -> dict[str, Work]:
    works: dict[str, Work] = {}
    for group in ("cast", "crew"):
        for row in credits.get(group, []):
            if not (work := _work(row)):
                continue
            entry = works.setdefault(work.key, work)
            entry.available_only |= work.available_only
            entry.tmdb_score = entry.tmdb_score or work.tmdb_score
            if group == "cast":
                entry.add_credit("cast", row.get("character"))
            else:
                job = row.get("job") or row.get("department") or ""
                entry.add_credit("crew", job)
    return works


async def person_detail(session: AsyncSession, user_id: int, person_id: int, language: str) -> PersonDetail:
    if not 0 < person_id < 2**63:
        raise HTTPException(404, "Unknown person")
    offline = False
    try:
        data = await TMDB(CachedHTTP()).get(
            f"person/{person_id}", language=language, append_to_response="combined_credits,translations"
        )
    except ProviderUnavailable:
        offline, data = True, {}
    works = _filmography(data.get("combined_credits", {}))
    # Match the provider and media type as well as the numeric ID. Local credits
    # keep the page useful offline and include manual associations absent on TMDB.
    credits = func.json_each(MediaItem.credits).table_valued("value")
    local = (
        select(
            MediaItem.id,
            func.json_extract(credits.c.value, "$.name").label("name"),
            func.json_extract(credits.c.value, "$.group").label("credit_group"),
            func.json_extract(credits.c.value, "$.role").label("role"),
        )
        .join_from(MediaItem, credits, true())
        .where(
            MediaItem.kind.in_(["movie", "series"]),
            visible_item_filter(),
            func.json_extract(credits.c.value, "$.source") == "tmdb",
            func.json_extract(credits.c.value, "$.id").cast(MediaItem.id.type) == person_id,
        )
    )
    names = list(await session.execute(local.execution_options(query_name="person.credits")))
    name = data.get("name") or next((r.name for r in names if r.name), None)
    if not name:
        raise HTTPException(503 if offline else 404, "Person unavailable")
    tmdb = MediaItem.provider_ids["tmdb"].as_string()
    matches = await session.execute(
        select(
            MediaItem.id,
            MediaItem.kind,
            tmdb.label("tmdb"),
            MediaItem.genres,
            MediaItem.provider_data["series_status"].label("status"),
        )
        .where(
            visible_item_filter(),
            or_(
                MediaItem.id.in_([r.id for r in names]),
                *[
                    and_(
                        MediaItem.kind == kind,
                        tmdb.in_([k.split(":")[2] for k in works if k.startswith(f"tmdb:{kind}:")]),
                    )
                    for kind in ("movie", "series")
                ],
            ),
        )
        .order_by(MediaItem.release_date.desc(), MediaItem.id)
        .execution_options(query_name="person.matches")
    )
    keys = {}
    statuses = {}
    local_exclusions = set()
    for match in matches:
        key = title_key(match.kind, match.tmdb, match.id)
        keys[match.id] = key
        if match.kind == "series":
            statuses[match.id] = stored_series_status(match.status, match.tmdb)
        if key.startswith("tmdb:") and any(genre.get("id") in _EXCLUDED_FILMOGRAPHY_GENRES for genre in match.genres):
            local_exclusions.add(key)
    available = []
    roles: dict[int, list[tuple[CreditGroup, str | None]]] = {}
    for row in names:
        is_crew = row.credit_group in {"director", "crew"} or (not row.credit_group and row.role == "Director")
        roles.setdefault(row.id, []).append(("crew" if is_crew else "cast", row.role))
    ids = list(keys)
    for start in range(0, len(ids), 80):
        for card in await item_cards(session, user_id, ids[start : start + 80]):
            key = keys[card.id]
            work = works.setdefault(key, Work(key=key, title=card.title[:500] or name, year=card.year))
            if key in local_exclusions:
                work.available_only = True
            for group, role in roles.get(card.id, []):
                work.add_credit(group, role)
            if card.availability == "available" and not work.item_id:
                work.item_id = card.id
                work.series_status = statuses.get(card.id)
                work.tmdb_score = card.tmdb_score or work.tmdb_score
                available.append(card)
    biography = data.get("biography")
    if not biography:
        translations = (data.get("translations") or {}).get("translations", [])
        biography = next(
            (
                row["data"]["biography"]
                for row in translations
                if row.get("iso_639_1") == "en" and (row.get("data") or {}).get("biography")
            ),
            None,
        )
    gender = data.get("gender")
    return PersonDetail(
        name=name,
        gender=_TMDB_GENDER.get(gender) if type(gender) is int else None,
        known_for_department=(data.get("known_for_department") or "").strip() or None,
        biography=biography,
        birthday=data.get("birthday"),
        deathday=data.get("deathday"),
        birthplace=data.get("place_of_birth"),
        portrait=image_url(data.get("profile_path"), size="w342"),
        available=available,
        # Keep credits for local titles even when excluded from both grids.
        works=sorted((w for w in works.values() if not w.available_only or w.item_id), key=lambda w: -(w.year or 0)),
        offline=offline,
    )


type RemoteKind = Literal["movie", "series"]


class RemoteDetail(BaseModel):
    release_date: date | None = None
    series_status: SeriesStatus | None = None
    in_watchlist: bool = False
    kind: RemoteKind
    title: str
    metadata_locale: str
    year: int | None
    duration_seconds: int | None
    tagline: str | None
    overview: str | None
    genres: list[dict[str, Any]]
    credits: list[dict[str, Any]]
    age_rating: str | None
    tmdb_score: float | None
    tmdb_vote_count: int | None
    poster_url: str | None
    backdrop_url: str | None
    trailer: TrailerSchema | None


async def remote_detail(kind: RemoteKind, tmdb_id: int, language: str) -> RemoteDetail:
    """Read a single TMDB title without importing it or fetching individual seasons."""
    if not 0 < tmdb_id < 2**63:
        raise HTTPException(404, "Unknown title")
    endpoint, ratings = ("movie", "release_dates") if kind == "movie" else ("tv", "content_ratings")
    try:
        data = await TMDB(CachedHTTP()).get(
            f"{endpoint}/{tmdb_id}", language=language, append_to_response=f"credits,translations,videos,{ratings}"
        )
    except ProviderUnavailable as error:
        raise HTTPException(503, "TMDB unavailable") from error
    if data.get("id") != tmdb_id or data.get("adult"):
        raise HTTPException(404, "Unknown title")
    proposal = tmdb_proposal(data, kind, language)
    fields = proposal.fields
    date = fields.get("release_date")
    runtime = data.get("runtime") if kind == "movie" else None
    return RemoteDetail(
        release_date=date,
        series_status=current_series_status(
            proposal.series_status, [day.isoformat() for day in proposal.episode_air_dates]
        ),
        kind=kind,
        # TMDB leaves a regional translation blank when it uses the original title.
        title=clean_title(data.get("title" if kind == "movie" else "name"))
        or fields.get("title")
        or fields.get("original_title")
        or "",
        metadata_locale=language,
        year=date.year if date else None,
        duration_seconds=runtime * 60 if type(runtime) is int and runtime > 0 else None,
        tagline=fields.get("tagline"),
        overview=fields.get("overview"),
        genres=fields.get("genres", []),
        credits=fields.get("credits", []),
        age_rating=(proposal.certifications or {}).get(language.partition("-")[2]),
        tmdb_score=proposal.tmdb_score or None,
        tmdb_vote_count=proposal.tmdb_vote_count,
        poster_url=proposal.artwork.get("poster"),
        backdrop_url=image_url(data.get("backdrop_path"), size="w1280"),
        trailer=next(iter(resolve_trailers(proposal.trailers or [])), None),
    )


_status_slots = asyncio.Semaphore(4)


async def series_statuses(ids: list[int]) -> dict[str, SeriesStatus]:
    # Combined credits omit status. Share cached TV responses across viewer locales.
    provider = TMDB(CachedHTTP())
    results: dict[str, SeriesStatus] = {}

    async def lookup(series_id: int) -> None:
        async with _status_slots:
            try:
                data = await provider.get(f"tv/{series_id}")
            except ProviderUnavailable:
                return
        if data.get("id") != series_id or data.get("adult"):
            return
        proposal = tmdb_proposal(data, "series", "en")
        status = current_series_status(proposal.series_status, [day.isoformat() for day in proposal.episode_air_dates])
        if status:
            results[str(series_id)] = status

    await asyncio.gather(*(lookup(series_id) for series_id in dict.fromkeys(ids)))
    return results
