"""Provider selection and local NFO precedence, with no catalogue writes."""

from pathlib import Path

from app.models.library import Library
from app.models.metadata import MediaItem
from app.services.media_names import movie_literal, movie_name, series_source, split_series_country, tag_year
from app.services.scan_workers import video_budget

from . import managers
from .episode_order import arrange
from .files import find_nfo, metadata_directory, read_nfo
from .http import CachedHTTP
from .providers import TMDB
from .series_matching import Durations, identify_series
from .types import IdentificationRequired, MetadataProposal, ProviderPaused, ProviderUnavailable


async def _fetch(
    item: MediaItem,
    library: Library | None,
    path: Path | None,
    http: CachedHTTP,
    child_files: dict[tuple[int, int], Path] | None = None,
    absolute_numbers: list[int] | None = None,
    duration: float | None = None,
    episode_durations: Durations | None = None,
    *,
    include_collection: bool = True,
) -> MetadataProposal:
    local = _local_metadata(item, path)
    if local and local.locked and item.kind != "series":
        return local
    pinned_identity = item.locked or "provider_ids" in (item.locked_fields or [])
    ids = {**(item.provider_ids or {}), **(local.fields.get("provider_ids", {}) if local else {})}
    if pinned_identity:
        ids = {**ids, **(item.provider_ids or {})}
    data = item.provider_data or {}
    year, literal = await _release_hint(item, library, path, local, ids)
    mappings = data.get("season_mappings", []) if item.kind == "series" else []
    manager_ids = {}
    try:
        if not (ids or mappings or pinned_identity) and path and library and item.kind in ("movie", "series"):
            manager_ids = await managers.lookup(item.kind, path, library.paths)
            if manager_ids:
                ids["tmdb"] = await managers.resolve(TMDB(http), manager_ids, item.kind, item.metadata_locale)
        if mappings and not ids:
            remote = MetadataProposal("series")
        else:
            remote = await _fetch_remote(
                item,
                ids,
                http,
                absolute_numbers or [],
                duration,
                year,
                literal=literal,
                library_paths=library.paths if library else [],
                child_files=child_files,
                episode_durations=episode_durations,
                include_collection=include_collection,
            )
        if manager_ids:
            _check_manager(item, manager_ids, remote)
        if item.kind == "series" and child_files:
            await arrange(TMDB(http), remote, item.metadata_locale, child_files, mappings)
    except ProviderPaused:
        raise
    except (ProviderUnavailable, IdentificationRequired) as error:
        if local and (local.locked or isinstance(error, ProviderUnavailable)):
            return local
        raise
    if local:
        _merge_local(remote, local)
    _overlay_child_nfos(remote, child_files or {}, item.metadata_locale)
    return remote


async def _release_hint(
    item: MediaItem, library: Library | None, path: Path | None, local: MetadataProposal | None, ids: dict[str, str]
) -> tuple[int | None, str | None]:
    data = item.provider_data or {}
    year = (data.get("discovery") or {}).get("year") or data.get("year")
    literal = None
    if not ids and path and library and item.kind == "movie":
        root = library.root_for(path)
        if not year:
            _, year, _ = movie_name(path, root)
        literal = movie_literal(path, root, item.title, year)
    if not year and local:
        year = local.release_year
    if not year and item.release_date:
        year = item.release_date.year
    if not ids and not year and path and item.kind == "movie":
        year = await video_budget.run(tag_year, path)
    return year, literal


def _local_metadata(item: MediaItem, path: Path | None) -> MetadataProposal | None:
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
    return local


def _merge_local(remote: MetadataProposal, local: MetadataProposal) -> None:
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


def _check_manager(item: MediaItem, ids: dict[str, str], remote: MetadataProposal) -> None:
    actual = remote.fields.get("provider_ids", {})
    if any(actual[k] != v for k, v in ids.items() if k in actual):
        raise IdentificationRequired("Conflicting external identities")
    if item.kind == "series":
        _, origin = split_series_country(item.title)
        if origin and origin not in remote.origins:
            raise IdentificationRequired("No confirmed series for this country")
    remote.provenance.setdefault("provider_ids", {})["resolved_from"] = {
        "provider": "sonarr" if item.kind == "series" else "radarr",
        "ids": ids,
    }


async def _fetch_remote(
    item: MediaItem,
    ids: dict[str, str],
    http: CachedHTTP,
    absolute_numbers: list[int],
    duration: float | None = None,
    year: int | None = None,
    *,
    literal: str | None = None,
    library_paths: list[str] | None = None,
    episode_durations: Durations | None = None,
    child_files: dict[tuple[int, int], Path] | None = None,
    include_collection: bool = True,
) -> MetadataProposal:
    year = year or (item.release_date.year if item.release_date else (item.provider_data or {}).get("year"))
    tmdb = TMDB(http)
    imdb_lookup = ids.get("imdb") if "tmdb" not in ids else None
    if "tmdb" not in ids:
        if imdb_lookup is not None:
            ids["tmdb"] = await tmdb.find_imdb(imdb_lookup, item.kind, item.metadata_locale)
        elif item.kind == "series":
            data = item.provider_data or {}
            ids["tmdb"] = await identify_series(
                tmdb,
                item.title,
                item.metadata_locale,
                year,
                child_files or {},
                episode_durations or {},
                series_source(
                    data.get("directory"), library_paths or [], next(iter((child_files or {}).values()), None)
                ),
            )
        elif literal:
            ids["tmdb"] = await tmdb.identify(
                item.title, item.kind, item.metadata_locale, year, duration, literal=literal
            )
        else:
            ids["tmdb"] = await tmdb.identify(item.title, item.kind, item.metadata_locale, year, duration)
    remote = await tmdb.fetch(ids["tmdb"], item.kind, item.metadata_locale, include_collection=include_collection)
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
    if absolute_numbers and not child_files:
        remote.children = await tmdb.absolute_episodes(ids["tmdb"], remote.children, set(absolute_numbers))
    return remote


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
