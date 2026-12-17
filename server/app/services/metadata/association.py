"""Read-only search hints and remote previews. Never fetch a series hierarchy for a preview."""

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Library, MediaFile, MediaItem, MediaItemFile
from app.services.media_names import clean_release_name, movie_name, parse_name

from .http import CachedHTTP
from .providers import TMDB, tmdb_proposal
from .types import MatchCandidate, ProviderUnavailable, positive_id


async def search_hint(session: AsyncSession, item: MediaItem, library: Library) -> tuple[str, int | None]:
    discovery = (item.provider_data or {}).get("discovery") or {}
    title = discovery.get("title") or item.title
    year = discovery.get("year") or (item.provider_data or {}).get("year")
    if item.kind == "series":
        directory = (item.provider_data or {}).get("directory")
        if directory and Path(directory) not in map(Path, library.paths):
            name = Path(directory).name
            folder, date, _ = parse_name(clean_release_name(name))
            return discovery.get("title") or folder or title, year or date
    if item.kind != "movie" or (year and discovery.get("title")):
        return title, year
    filename = await session.scalar(
        select(MediaFile.file_path)
        .join(MediaItemFile, MediaItemFile.media_file_id == MediaFile.id)
        .where(MediaItemFile.item_id == item.id, MediaFile.deleted_at.is_(None))
        .order_by(MediaItemFile.position, MediaFile.id)
        .limit(1)
    )
    if not filename:
        return title, year
    path, root = Path(filename), library.root_for(Path(filename))
    name, date, _ = movie_name(path, root)
    if not date and path.parent != root and path.is_relative_to(root):
        folder, folder_year, _ = parse_name(clean_release_name(path.parent.name))
        if folder_year:
            return folder, folder_year
    return name or title, date or year


async def preview_match(provider: str, identifier: str, kind: str, locale: str) -> MatchCandidate:
    http = CachedHTTP()
    creators = []
    runtime = None
    tmdb = TMDB(http)
    if provider == "imdb":
        identifier = await tmdb.find_imdb(identifier, kind, locale)
        provider = "tmdb"
    endpoint = "tv" if kind == "series" else kind
    params = {"language": locale}
    if kind == "movie":
        params["append_to_response"] = "credits"
    data = await tmdb.get(f"{endpoint}/{positive_id(identifier)}", **params)
    if str(data.get("id")) != identifier:
        raise ProviderUnavailable("Unexpected TMDB identity")
    proposal = tmdb_proposal(data, kind, locale)
    runtime = data.get("runtime")
    creators = [person["name"] for person in data.get("created_by") or [] if person.get("name")]
    fields = proposal.fields
    released = fields.get("release_date")
    return MatchCandidate(
        provider,
        identifier,
        kind,
        fields.get("title") or "",
        fields.get("original_title") or "",
        released.year if released else None,
        fields.get("overview") or "",
        proposal.artwork.get("poster"),
        directors=[
            row["name"] for row in fields.get("credits", []) if row.get("group") == "director" and row.get("name")
        ],
        creators=creators,
        runtime=runtime,
    )
