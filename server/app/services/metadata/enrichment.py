"""Provider selection and local NFO precedence, with no catalogue writes."""

from pathlib import Path

from app.models.library import Library
from app.models.metadata import MediaItem
from app.services.media_names import movie_name, tag_year
from app.services.scan_workers import video_budget

from .files import find_nfo, metadata_directory, read_nfo
from .http import CachedHTTP
from .providers import TMDB, AniBridge, AniDB
from .types import IdentificationRequired, MetadataProposal, ProviderPaused, ProviderUnavailable


async def _fetch(
    item: MediaItem,
    library: Library | None,
    path: Path | None,
    http: CachedHTTP,
    child_files: dict[tuple[int, int], Path] | None = None,
    absolute_numbers: list[int] | None = None,
    duration: float | None = None,
    *,
    include_collection: bool = True,
) -> MetadataProposal:
    local = read_nfo(nfo, item.kind, item.metadata_locale) if path and (nfo := find_nfo(path, item.kind)) else None
    if local and local.internal_export:
        local = None
    pinned_identity = item.locked or "provider_ids" in (item.locked_fields or [])
    if (
        local
        and pinned_identity
        and any(
            provider in (item.provider_ids or {}) and item.provider_ids[provider] != identifier
            for provider, identifier in local.fields.get("provider_ids", {}).items()
        )
    ):
        local = None
    if local and local.locked and item.kind != "series":
        return local
    ids = {**(item.provider_ids or {}), **(local.fields.get("provider_ids", {}) if local else {})}
    if pinned_identity:
        ids = {**ids, **(item.provider_ids or {})}
    data = item.provider_data or {}
    year = (data.get("discovery") or {}).get("year") or data.get("year")
    if not ids and not year and path and library and item.kind == "movie":
        _, year, _ = movie_name(path, Path(library.path), anime=library.metadata_profile == "anime")
    if not year and local:
        year = local.release_year
    if not year and item.release_date:
        year = item.release_date.year
    if not ids and not year and path and item.kind == "movie":
        year = await video_budget.run(tag_year, path)
    try:
        remote = await _fetch_remote(
            item,
            library,
            ids,
            http,
            absolute_numbers or [],
            duration,
            year,
            child_files=child_files,
            include_collection=include_collection,
        )
    except ProviderPaused:
        raise
    except (ProviderUnavailable, IdentificationRequired) as error:
        if local and (local.locked or isinstance(error, ProviderUnavailable)):
            return local
        raise
    if local:
        identifiers = {**remote.fields.get("provider_ids", {}), **local.fields.get("provider_ids", {})}
        identity_provenance = {**remote.provenance.get("provider_ids", {}), **local.provenance.get("provider_ids", {})}
        if local.locked:
            remote.fields = dict(local.fields)
            remote.provenance = dict(local.provenance)
            remote.artwork = dict(local.artwork)
        else:
            remote.fields.update(local.fields)
            remote.provenance.update(local.provenance)
            remote.artwork.update(local.artwork)
        remote.locked = local.locked
        remote.fields["provider_ids"] = identifiers
        remote.provenance["provider_ids"] = identity_provenance
        remote.locked_fields = local.locked_fields
    _overlay_child_nfos(remote, child_files or {}, item.metadata_locale)
    return remote


async def _fetch_remote(
    item: MediaItem,
    library: Library | None,
    ids: dict[str, str],
    http: CachedHTTP,
    absolute_numbers: list[int],
    duration: float | None = None,
    year: int | None = None,
    *,
    child_files: dict[tuple[int, int], Path] | None = None,
    include_collection: bool = True,
) -> MetadataProposal:
    anime_profile = library is not None and library.metadata_profile == "anime" and item.kind != "collection"
    preferred = (item.provider_data or {}).get("identification_source")
    year = year or (item.release_date.year if item.release_date else (item.provider_data or {}).get("year"))
    if not ids and anime_profile:
        ids["anidb"] = await AniDB(http).identify(item.title, item.kind, item.metadata_locale, year)
    if "anidb" in ids and (preferred == "anidb" or "tmdb" not in ids):
        remote = await AniDB(http).fetch(ids["anidb"], item.kind, item.metadata_locale)
        released = remote.fields.get("release_date")
        if not item.provider_ids and year and released and year != released.year:
            raise IdentificationRequired("The anime release year conflicts with the filename")
        if absolute_numbers:
            _confirm_anidb_entry_order(remote, absolute_numbers)
        return remote
    tmdb = TMDB(http)
    imdb_lookup = ids.get("imdb") if "tmdb" not in ids else None
    if "tmdb" not in ids:
        if imdb_lookup is not None:
            ids["tmdb"] = await tmdb.find_imdb(imdb_lookup, item.kind, item.metadata_locale)
        elif item.kind == "series" and not year and child_files:
            ids["tmdb"] = await tmdb.identify_by_episodes(item.title, item.metadata_locale, child_files)
        else:
            ids["tmdb"] = await tmdb.identify(item.title, item.kind, item.metadata_locale, year, duration)
    remote = await tmdb.fetch(ids["tmdb"], item.kind, item.metadata_locale, include_collection=include_collection)
    if library and library.compact_stills and item.kind == "series":
        for season in remote.children:
            for episode in season.children:
                if still := episode.artwork.get("backdrop"):
                    episode.artwork["backdrop"] = still.replace(
                        "https://image.tmdb.org/t/p/w780/", "https://image.tmdb.org/t/p/w300/", 1
                    )
    if imdb_lookup is not None:
        identifiers = remote.fields.setdefault("provider_ids", {})
        if identifiers.get("imdb", imdb_lookup) != imdb_lookup:
            raise IdentificationRequired("The retrieved work contradicts the supplied IMDb identifier")
        identifiers["imdb"] = imdb_lookup
        remote.provenance.setdefault("provider_ids", {})["resolved_from"] = {
            "provider": "imdb",
            "id": imdb_lookup,
            "source": "tmdb/find",
            "provenance": (item.provenance or {}).get("provider_ids", {}),
        }
    if anime_profile:
        await _enrich_anime(item, ids, remote, http, absolute_numbers)
    return remote


def _confirm_anidb_entry_order(remote: MetadataProposal, absolute_numbers: list[int]) -> None:
    known = {
        child.fields["episode_number"]
        for season in remote.children
        if season.fields.get("season_number") == 1
        for child in season.children
    }
    remote.absolute_placements = {number: (1, number) for number in absolute_numbers if number in known}
    remote.order_confirmed = True
    for season in remote.children:
        season.order_confirmed = True
        for episode in season.children:
            episode.order_confirmed = True


async def _enrich_anime(
    item: MediaItem, ids: dict[str, str], remote: MetadataProposal, http: CachedHTTP, absolute_numbers: list[int]
) -> None:
    anime_ids = [ids["anidb"]] if "anidb" in ids else await AniBridge(http).anime_ids(ids["tmdb"], item.kind)
    if len(anime_ids) > 1:
        raise IdentificationRequired("Several AniDB entries match; select the anime mapping")
    if not anime_ids:
        return
    anime = await AniDB(http).fetch(anime_ids[0], item.kind, item.metadata_locale)
    for key in ("keywords", "aliases"):
        remote.fields[key] = anime.fields.get(key, remote.fields.get(key, []))
        remote.provenance[key] = anime.provenance.get(key, {})
    remote.fields["provider_ids"]["anidb"] = anime_ids[0]
    for number in absolute_numbers:
        placement = await AniBridge(http).map_absolute_episode(anime_ids[0], number, ids["tmdb"])
        if placement:
            remote.absolute_placements[number] = placement


def _overlay_child_nfos(proposal: MetadataProposal, files: dict[tuple[int, int], Path], locale: str) -> None:
    for season in proposal.children:
        if season.kind != "season":
            continue
        number = season.fields.get("season_number")
        paths = [path for (season_number, _), path in files.items() if season_number == number]
        if paths and (nfo := paths[0].parent / "season.nfo").is_file():
            _overlay_local(season, read_nfo(nfo, "season", locale), nfo.parent)
        for episode in season.children:
            path = files.get((int(number), int(episode.fields["episode_number"]))) if number is not None else None
            if path and (nfo := find_nfo(path, "episode")):
                _overlay_local(episode, read_nfo(nfo, "episode", locale), nfo.parent)


def _overlay_local(target: MetadataProposal, local: MetadataProposal, directory: Path) -> None:
    if local.internal_export:
        return
    for provider, identifier in local.fields.get("provider_ids", {}).items():
        current = target.fields.get("provider_ids", {}).get(provider)
        if current and current != identifier:
            raise IdentificationRequired("Local episode NFO identity conflicts with the series numbering")
    target.fields.update(local.fields)
    target.provenance.update(local.provenance)
    target.locked_fields = local.locked_fields
    target.locked = local.locked
    for role, source in local.artwork.items():
        if not source.startswith(("https://", "http://")):
            candidate = (directory / source).resolve()
            if not candidate.is_relative_to(directory.resolve()) and not candidate.is_relative_to(
                (metadata_directory() / "artwork").resolve()
            ):
                raise ValueError("NFO artwork must be in the media directory")
            source = str(candidate)
        target.artwork[role] = source
