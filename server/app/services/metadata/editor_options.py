"""On-demand choices for the administrator's metadata editor."""

import asyncio
import re
from typing import Literal

from PIL import Image
from pydantic import BaseModel
from sqlalchemy import case, func, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.metadata import Artwork, CollectionRef, MediaItem

from .credentials import tmdb_token
from .files import store_artwork
from .http import CachedHTTP, download, paced_download
from .providers import TMDB, image_url
from .types import positive_id

SuggestionField = Literal[
    "genres",
    "keywords",
    "studios",
    "countries",
    "aliases",
    "directors",
    "cast",
    "title",
    "original_title",
    "sort_title",
    "tagline",
    "overview",
    "original_language",
]
ImageRole = Literal["poster", "backdrop"]


class ArtworkOption(BaseModel):
    role: ImageRole
    path: str
    preview_url: str
    language: str | None


def _ranked(query, name, q: str):
    key = func.ferelix_search_key(name)
    term = func.ferelix_search_key(q)
    position = func.instr(key, term)
    return query.where(position > 0).order_by(case((key == term, 0), (position == 1, 1), else_=2), key, name)


async def collection_suggestions(session: AsyncSession, q: str) -> list[CollectionRef]:
    query = select(MediaItem.id, MediaItem.title).where(MediaItem.kind == "collection", MediaItem.title != "")
    rows = await session.execute(_ranked(query, MediaItem.title, q).order_by(MediaItem.id).limit(20))
    return [CollectionRef(id=id_, title=title) for id_, title in rows]


async def suggestions(session: AsyncSession, field: SuggestionField, q: str) -> list[str]:
    if field in {"title", "original_title", "sort_title", "tagline", "overview", "original_language"}:
        column = getattr(MediaItem, field)
        if field == "sort_title":
            column = func.coalesce(func.nullif(column, ""), MediaItem.title)
        query = select(column.label("name")).where(column != "")
    else:
        people = field in {"directors", "cast"}
        column = MediaItem.credits if people else getattr(MediaItem, field)
        rows = func.json_each(column).table_valued("value", "type")
        entry = rows.c.value
        plain = field in {"countries", "aliases"}
        name = entry if plain else func.json_extract(entry, "$.name")
        query = select(name.label("name")).select_from(MediaItem).join(rows, true())
        query = query.where(rows.c.type == ("text" if plain else "object"), func.typeof(name) == "text", name != "")
        if people:
            query = query.where(func.json_extract(entry, "$.group") == ("director" if field == "directors" else "cast"))
    # Fold distinct values, not every copy of a genre across the library.
    values = query.distinct().subquery()
    ranked = _ranked(select(values.c.name), values.c.name, q)
    return list(await session.scalars(ranked.limit(300 if field == "countries" else 20)))


async def _endpoint(session: AsyncSession, item: MediaItem) -> str | None:
    if item.kind in {"season", "episode"}:
        series = await session.get(MediaItem, item.series_id) if item.series_id else None
        if not series or item.season_number is None:
            return None
        identifier = (series.provider_ids or {}).get("tmdb")
        number = item.season_number
        for mapping in (series.provider_data or {}).get("season_mappings", []):
            if mapping["local"] == number:
                identifier, number = mapping["tmdb"], mapping["season"]
                break
        if not identifier:
            return None
        path = f"tv/{positive_id(identifier)}/season/{number}"
        if item.kind == "episode":
            return f"{path}/episode/{item.episode_number}/images" if item.episode_number is not None else None
        return f"{path}/images"
    if not (identifier := item.provider_ids.get("tmdb")):
        return None
    kind = "tv" if item.kind == "series" else item.kind
    return f"{kind}/{positive_id(identifier)}/images"


async def artwork_options(session: AsyncSession, item: MediaItem) -> list[ArtworkOption]:
    if not tmdb_token() or not (endpoint := await _endpoint(session, item)):
        return []
    data = await TMDB(CachedHTTP()).get(endpoint)
    current = {
        (role, "/" + source.rsplit("/", 1)[-1])
        for role, source in await session.execute(
            select(Artwork.role, Artwork.source).where(Artwork.item_id == item.id)
        )
        if source.startswith("https://image.tmdb.org/t/p/")
    }
    options: dict[tuple[ImageRole, str], ArtworkOption] = {}
    groups: dict[str, ImageRole] = {"posters": "poster", "backdrops": "backdrop", "stills": "backdrop"}
    for group, role in groups.items():
        for row in data.get(group) or []:
            path = row.get("file_path") if isinstance(row, dict) else None
            if not isinstance(path, str) or not re.fullmatch(r"/[A-Za-z0-9_-]+\.(?:jpg|png|webp)", path):
                continue
            preview = image_url(path, size="w342" if role == "poster" else "w300")
            if preview and (role, path) not in current:
                options[role, path] = ArtworkOption(
                    role=role, path=path, preview_url=preview, language=row.get("iso_639_1")
                )

    locale = item.metadata_locale.split("-")[0].lower()

    def rank(option: ArtworkOption) -> int:
        languages = [locale, None, "en"] if option.role == "poster" else [None, locale, "en"]
        return languages.index(option.language) if option.language in languages else len(languages)

    return sorted(options.values(), key=rank)


async def prepare_artwork(
    session: AsyncSession, item: MediaItem, selected: dict[ImageRole, str], files: dict[str, bytes]
) -> dict[str, tuple[str, str]]:
    if selected:
        available = {(option.role, option.path) for option in await artwork_options(session, item)}
        if not selected.items() <= available or files.keys() & selected.keys():
            raise ValueError("Invalid artwork selection")
        for role, path in selected.items():
            url = image_url(path, size="original")
            if not url:
                raise ValueError("Invalid image path")
            files[role] = await paced_download(download, url)
    try:
        return {role: await asyncio.to_thread(store_artwork, data) for role, data in files.items()}
    except (OSError, Image.DecompressionBombError) as error:
        raise ValueError("Invalid artwork") from error
