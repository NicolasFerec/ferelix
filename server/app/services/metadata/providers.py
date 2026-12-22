"""TMDB adapter. Provider identity and episode mapping are never guessed."""

import asyncio
import json
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from itertools import batched
from typing import Any
from urllib.parse import urlencode

from app.services.media_names import numeric_title
from app.services.titles import clean_title, display_title

from .credentials import tmdb_token
from .http import CachedHTTP
from .portraits import portrait_source
from .trailers import select_trailers
from .types import (
    IdentificationRequired,
    MatchCandidate,
    MetadataProposal,
    ProviderUnavailable,
    parse_date,
    positive_id,
)


def normalized_title(value: str) -> str:
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", value).casefold()).strip()


def _exact_titles(candidates: list[MatchCandidate], title: str) -> list[MatchCandidate]:
    key = normalized_title(title)
    return [
        candidate
        for candidate in candidates
        if key and key in {normalized_title(candidate.title), normalized_title(candidate.original_title)}
    ]


def select_match(candidates: list[MatchCandidate], title: str, year: int | None) -> MatchCandidate:
    """Auto-identification requires an exact title and a corroborating year."""
    matches = [row for row in _exact_titles(candidates, title) if year and row.year == year]
    if len(matches) != 1:
        raise IdentificationRequired("Choose the matching work; automatic identification is ambiguous")
    return matches[0]


_DETAILS = "translations,credits,keywords,alternative_titles,external_ids,videos"
_MOVIE_DETAILS = _DETAILS + ",release_dates"
_SERIES_DETAILS = _DETAILS + ",content_ratings"


def _detail_params(kind: str, locale: str) -> dict[str, str]:
    language = locale.partition("-")[0]
    return {
        "language": locale,
        "append_to_response": _MOVIE_DETAILS if kind == "movie" else _SERIES_DETAILS,
        "include_video_language": "en" if language == "en" else f"{language},en",
    }


class TMDB:
    def __init__(self, http: CachedHTTP, token: str | None = None):
        self.http = http
        self.token = token if token is not None else tmdb_token()

    async def get(self, path: str, *, archive: str = "", **params: Any) -> dict[str, Any]:
        if not self.token:
            raise ProviderUnavailable("Configure FERELIX_TMDB_TOKEN to retrieve TMDB metadata")
        headers = None
        if re.fullmatch(r"[0-9a-fA-F]{32}", self.token):
            params["api_key"] = self.token
        else:
            headers = {"Authorization": f"Bearer {self.token}"}
        url = f"https://api.themoviedb.org/3/{path}?{urlencode(params)}"
        result = await self.http.json(url, "tmdb", headers=headers, days=30 if archive else 1, version=archive)
        if not isinstance(result, dict) or result.get("success") is False:
            raise ProviderUnavailable("TMDB returned an invalid response")
        return result

    async def search(self, query: str, kind: str, locale: str, *, year: int | None = None) -> list[MatchCandidate]:
        endpoint = "tv" if kind == "series" else kind
        filters: dict[str, Any] = (
            {("primary_release_year" if kind == "movie" else "first_air_date_year"): year}
            if year and kind != "collection"
            else {}
        )
        data = await self.get(f"search/{endpoint}", query=query, language=locale, include_adult="false", **filters)
        results = []
        for row in data.get("results", [])[:20]:
            released = parse_date(row.get("release_date") or row.get("first_air_date"))
            runtime = row.get("runtime")
            results.append(
                MatchCandidate(
                    "tmdb",
                    str(row["id"]),
                    kind,
                    display_title(
                        row.get("title") or row.get("name"), row.get("original_title") or row.get("original_name")
                    ),
                    row.get("original_title") or row.get("original_name", ""),
                    released.year if released else None,
                    row.get("overview", ""),
                    image_url(row.get("poster_path"), size="w342"),
                    runtime=runtime if kind == "movie" and type(runtime) is int and runtime > 0 else None,
                )
            )
        return results

    async def series_evidence(self, identifier: str, locale: str) -> dict[str, Any]:
        data = await self.get(f"tv/{positive_id(identifier)}", **_detail_params("series", locale))
        if str(data.get("id")) != identifier:
            raise ProviderUnavailable("TMDB returned a different series identity")
        return data

    async def _numeric_movie(
        self, title: str, literal: str, locale: str, year: int | None, duration: float | None
    ) -> str | None:
        """Compare exact identities across languages before accepting a numeric title."""

        async def exact(query: str, date: int | None) -> dict[str, MatchCandidate]:
            found = {}
            for language in [locale] if locale.lower().startswith("en") else [locale, "en-US"]:
                rows = await self.search(query, "movie", language, year=date)
                for row in _exact_titles(rows, query):
                    if date is None or row.year == date:
                        found[row.provider_id] = row
            return found

        full = await exact(literal, None)
        if not full:
            return None  # Keep the regular dated search and its adjacent-year safeguards.
        dated = await exact(title, year) if year else {}
        pool = {**dated, **full}
        if len(pool) == 1 and not duration:
            return next(iter(pool))
        if duration and duration > 0:
            winner = await self._match_runtime(list(pool.values()), None, duration, locale)
            if winner or not year:
                return winner
            return await self._adjacent_movie(title, year, duration, locale)
        raise IdentificationRequired("No unique numeric movie title compatible with the file")

    async def identify(
        self,
        title: str,
        kind: str,
        locale: str,
        year: int | None,
        duration: float | None,
        *,
        literal: str | None = None,
    ) -> str:
        if kind == "movie" and (literal or (not year and numeric_title(title))):
            identifier = await self._numeric_movie(title, literal or title, locale, year, duration)
            if identifier:
                return identifier
        if not year or not normalized_title(title):
            raise IdentificationRequired("A title and release year are required")
        languages = (locale,) if locale.lower().startswith("en") else (locale, "en-US")
        checked = set()
        for language in languages:
            rows = await self.search(title, kind, language, year=year)
            exact = [row for row in _exact_titles(rows, title) if row.year == year and row.provider_id not in checked]
            if not exact:
                continue
            if kind != "movie" or not duration or duration <= 0:
                return select_match(exact, title, year).provider_id
            if identifier := await self._match_runtime(exact, year, duration, locale):
                return identifier
            checked.update(row.provider_id for row in exact)

        if kind != "movie" or not duration or duration <= 0:
            raise IdentificationRequired("No matching title and release year")

        return await self._adjacent_movie(title, year, duration, locale)

    async def _adjacent_movie(self, title: str, year: int, duration: float, locale: str) -> str:
        languages = (locale,) if locale.lower().startswith("en") else (locale, "en-US")
        # A festival premiere and the main theatrical release may straddle years.
        adjacent = {}
        for nearby in (year - 1, year + 1):
            for language in languages:
                rows = await self.search(title, "movie", language, year=nearby)
                for row in _exact_titles(rows, title):
                    if row.year == nearby:
                        adjacent[row.provider_id] = row
        if identifier := await self._match_runtime(list(adjacent.values()), year, duration, locale):
            return identifier
        raise IdentificationRequired("No unique title, release year and runtime")

    async def _match_runtime(
        self,
        pool: list[MatchCandidate],
        year: int | None,
        duration: float,
        locale: str,
    ) -> str | None:
        if len(pool) > 6:
            raise IdentificationRequired("Too many movies with the same title")
        matches = []
        minutes = duration / 60
        for candidate in pool:
            identifier = positive_id(candidate.provider_id)
            unique = len(pool) == 1 and (year is None or candidate.year == year)
            # Reuse the normal details response through CachedHTTP for the common case.
            params = (
                _detail_params("movie", locale)
                if unique
                else {"language": locale, "append_to_response": "release_dates"}
            )
            data = await self.get(f"movie/{identifier}", **params)
            runtime = data.get("runtime")
            if str(data.get("id")) != identifier:
                raise ProviderUnavailable("TMDB returned a different identity")
            if not isinstance(runtime, int) or runtime <= 0:
                if unique:
                    return identifier
                raise IdentificationRequired("Cannot rule out a movie with missing details")
            if (
                year is not None
                and candidate.year != year
                and not any(
                    (date := parse_date(release.get("release_date"))) and date.year == year
                    for country in (data.get("release_dates") or {}).get("results", [])
                    for release in country.get("release_dates", [])
                )
            ):
                continue
            # A PAL transfer can run about 4% faster, before rounding to minutes.
            if abs(runtime - minutes) <= max(2, minutes * (0.06 if unique else 0.05)):
                matches.append(identifier)
        if not matches:
            return None
        if len(matches) != 1:
            raise IdentificationRequired("Runtime does not identify a unique movie")
        return matches[0]

    async def find_imdb(self, identifier: str, kind: str, locale: str) -> str:
        """Resolve a supplied IMDb title ID without weakening it into a title search."""
        if kind not in {"movie", "series"} or not re.fullmatch(r"tt[0-9]+", identifier):
            raise IdentificationRequired("A valid IMDb title identifier is required")
        data = await self.get(f"find/{identifier}", external_source="imdb_id", language=locale)
        matches = data.get("movie_results" if kind == "movie" else "tv_results")
        if not isinstance(matches, list) or len(matches) != 1 or not isinstance(matches[0], dict):
            raise IdentificationRequired("The IMDb identifier does not resolve to exactly one work of this type")
        try:
            return positive_id(str(matches[0].get("id", "")))
        except ValueError as error:
            raise IdentificationRequired("TMDB returned an invalid identity for this IMDb identifier") from error

    async def fetch(
        self, identifier: str, kind: str, locale: str, *, include_collection: bool = True
    ) -> MetadataProposal:
        identifier = positive_id(identifier)
        if kind == "collection":
            return await self.collection(identifier, locale)
        endpoint = "movie" if kind == "movie" else "tv"
        data = await self.get(f"{endpoint}/{identifier}", **_detail_params(kind, locale))
        if str(data.get("id")) != identifier:
            raise ProviderUnavailable("TMDB returned a different identity")
        proposal = tmdb_proposal(data, kind, locale)
        if include_collection and kind == "movie" and (data.get("belongs_to_collection") or {}).get("id"):
            proposal.collection = await self.collection(str(data["belongs_to_collection"]["id"]), locale)
        if kind == "series":
            seasons = data.get("seasons")
            if not isinstance(seasons, list) or len(seasons) > 200:
                raise ProviderUnavailable("TMDB did not return a supported season catalogue")
            # A subsequent season must already have aired. Changes to the season
            # summary (including episode count) invalidate the longer-lived cache.
            cutoff = datetime.now(UTC).date() - timedelta(days=30)
            mature = max(
                (s["season_number"] for s in seasons if (air := parse_date(s.get("air_date"))) and air < cutoff),
                default=0,
            )
            for batch in batched(seasons, 3):
                responses = await asyncio.gather(
                    *(
                        self.get(
                            f"tv/{identifier}/season/{season['season_number']}",
                            language=locale,
                            append_to_response="translations",
                            archive=json.dumps(season, sort_keys=True) if 0 < season["season_number"] < mature else "",
                        )
                        for season in batch
                    )
                )
                for summary, details in zip(batch, responses, strict=True):
                    number = summary["season_number"]
                    if "vote_average" not in details and "vote_average" in summary:
                        details = {**details, "vote_average": summary["vote_average"]}
                    child = tmdb_proposal(details, "season", locale)
                    child.fields["season_number"] = number
                    episodes = details.get("episodes")
                    if not isinstance(episodes, list) or len(episodes) > 5000:
                        raise ProviderUnavailable("TMDB did not return a complete episode catalogue")
                    numbers = [episode.get("episode_number") for episode in episodes]
                    if any(type(number) is not int or number < 0 for number in numbers) or len(set(numbers)) != len(
                        numbers
                    ):
                        raise ProviderUnavailable("TMDB returned ambiguous episode numbers")
                    for episode in episodes:
                        ep = tmdb_proposal(episode, "episode", locale)
                        ep.fields["season_number"] = number
                        ep.fields["episode_number"] = episode["episode_number"]
                        ep.order_confirmed = True
                        ep.hierarchy_complete = True
                        child.children.append(ep)
                    child.hierarchy_complete = True
                    child.order_confirmed = True
                    proposal.children.append(child)
            proposal.hierarchy_complete = True
            proposal.order_confirmed = True
        return proposal

    async def absolute_episodes(
        self, identifier: str, seasons: list[MetadataProposal], numbers: set[int]
    ) -> list[MetadataProposal]:
        """Keep local numbers. Never derive them by summing seasonal episode counts."""
        regular = [s for s in seasons if s.fields.get("season_number", 0) > 0]
        if len(regular) == 1 and regular[0].fields["season_number"] == 1:
            indexed = {ep.fields["episode_number"]: ep for ep in regular[0].children}
        else:
            data = await self.get(f"tv/{identifier}/episode_groups")
            groups = [g for g in data.get("results", []) if g.get("type") == 2]
            if len(groups) != 1 or not re.fullmatch(r"[a-zA-Z0-9_-]+", str(groups[0].get("id") or "")):
                return []
            group = await self.get(f"tv/episode_group/{groups[0]['id']}")
            parts = group.get("groups") or []
            if len(parts) != 1:
                return []
            entries = parts[0].get("episodes") or []
            by_id = {ep.fields["provider_ids"]["tmdb"]: ep for season in seasons for ep in season.children}
            indexed = {}
            seen = set()
            for entry in entries:
                order = entry.get("order")
                key = str(entry.get("id"))
                if type(order) is not int or order < 0 or order + 1 in indexed or key in seen or key not in by_id:
                    return []
                seen.add(key)
                indexed[order + 1] = by_id[key]
            if set(indexed) != set(range(1, len(entries) + 1)):
                return []
        result = []
        for number in sorted(numbers & indexed.keys()):
            episode = indexed[number]
            episode.fields.update(season_number=None, episode_number=number)
            result.append(episode)
        return result

    async def collection(self, identifier: str, locale: str) -> MetadataProposal:
        data = await self.get(f"collection/{positive_id(identifier)}", language=locale)
        if str(data.get("id")) != identifier:
            raise ProviderUnavailable("TMDB returned a different collection identity")
        parts = data.get("parts")
        if not isinstance(parts, list) or len(parts) > 1000:
            raise ProviderUnavailable("TMDB did not return a complete collection")
        result = tmdb_proposal(data, "collection", locale)
        result.children = [tmdb_proposal(row, "movie", locale) for row in parts]
        dates = [child.fields.get("release_date") for child in result.children]
        result.hierarchy_complete = True
        result.order_confirmed = all(dates) and len(set(dates)) == len(dates)
        for child in result.children:
            child.order_confirmed = result.order_confirmed
        return result


def image_url(path: Any, *, size: str = "w780") -> str | None:
    return f"https://image.tmdb.org/t/p/{size}{path}" if isinstance(path, str) and path.startswith("/") else None


def movie_certifications(releases: list[dict[str, Any]]) -> dict[str, str]:
    """Prefer a rated theatrical release, then digital, physical, TV and premieres."""
    priority = {3: 0, 2: 1, 4: 2, 5: 3, 6: 4, 1: 5}
    selected: dict[str, tuple[int, str, str]] = {}
    for market in releases:
        country = market.get("iso_3166_1")
        if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country):
            continue
        for release in market.get("release_dates") or []:
            label = release.get("certification")
            if not isinstance(label, str) or not label.strip():
                continue
            rank = (priority.get(release.get("type"), 6), release.get("release_date") or "9999", label.strip())
            if country not in selected or rank < selected[country]:
                selected[country] = rank
    return {country: choice[2] for country, choice in selected.items()}


def series_certifications(rows: list[dict[str, Any]]) -> dict[str, str]:
    ratings: dict[str, str] = {}
    for row in rows:
        country = row.get("iso_3166_1")
        label = row.get("rating")
        if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country):
            continue
        if isinstance(label, str) and label.strip():
            ratings.setdefault(country, label.strip())
    return ratings


def tmdb_proposal(data: dict[str, Any], kind: str, locale: str) -> MetadataProposal:  # ruff: ignore[complex-structure]
    result = MetadataProposal(kind, origins=data.get("origin_country") or [])
    videos = data.get("videos")
    if kind in ("movie", "series") and isinstance(videos, dict) and isinstance(videos.get("results"), list):
        result.trailers = select_trailers(videos["results"], locale)
    if kind in ("movie", "series", "season", "episode"):
        votes = data.get("vote_count")
        score = data.get("vote_average")
        # Season summaries often contain only the average.
        if (type(votes) is int and votes == 0) or (kind == "season" and votes is None and score == 0):
            result.tmdb_score = 0
        elif (
            ((type(votes) is int and votes > 0) or (kind == "season" and votes is None))
            and isinstance(score, (float, int))
            and not isinstance(score, bool)
            and 0 < score <= 10
        ):
            result.tmdb_score = score
            result.tmdb_vote_count = votes
    if kind == "movie" and isinstance((data.get("release_dates") or {}).get("results"), list):
        result.certifications = movie_certifications(data["release_dates"]["results"])
    if kind == "series" and isinstance((data.get("content_ratings") or {}).get("results"), list):
        result.certifications = series_certifications(data["content_ratings"]["results"])
    if kind == "series" and isinstance(data.get("status"), str):
        result.series_status = {
            "Returning Series": "returning",
            "Planned": "planned",
            "In Production": "production",
            "Ended": "ended",
            "Canceled": "canceled",
            "Cancelled": "canceled",
            "Pilot": "pilot",
        }.get(data["status"].strip())
        for key in ("last_episode_to_air", "next_episode_to_air"):
            episode = data.get(key)
            if isinstance(episode, dict) and (air_date := parse_date(episode.get("air_date"))):
                result.episode_air_dates.append(air_date)
    fields: dict[str, Any] = {
        "title": clean_title(data.get("title") or data.get("name")),
        "original_title": data.get("original_title") or data.get("original_name"),
        "overview": data.get("overview"),
        "tagline": data.get("tagline"),
        "original_language": data.get("original_language"),
        "release_date": parse_date(data.get("release_date") or data.get("first_air_date") or data.get("air_date")),
        "provider_ids": {"tmdb": str(data["id"])},
        "metadata_locale": locale,
    }
    for key in ("genres",):
        if key in data:
            fields[key] = data[key]
    if "keywords" in data:
        fields["keywords"] = data["keywords"].get("keywords", data["keywords"].get("results", []))
    if "credits" in data or data.get("guest_stars"):
        credits = data.get("credits") or {}
        cast = credits.get("cast") or data.get("guest_stars") or []
        # Directors can appear hundreds of entries into a film's technical credits.
        directors = [row for row in credits.get("crew") or [] if row.get("job") == "Director"]
        fields["credits"] = [
            {
                "id": row.get("id"),
                "name": row.get("name"),
                "role": row.get("character") if group == "cast" else row.get("job"),
                "department": "Acting" if group == "cast" else row.get("department"),
                "group": group,
                "source": "tmdb",
                "portrait": portrait_source(image_url(row.get("profile_path"), size="w185"))
                if group == "cast"
                else None,
            }
            for group, people in (("cast", cast), ("director", directors))
            for row in people[:50]
        ]
    if "production_companies" in data:
        fields["studios"] = [{"id": row["id"], "name": row["name"]} for row in data["production_companies"]]
    if "production_countries" in data:
        fields["countries"] = [row["iso_3166_1"] for row in data["production_countries"]]
    alternatives = data.get("alternative_titles", {})
    fields["aliases"] = sorted({row["title"] for row in alternatives.get("titles", alternatives.get("results", []))})
    external = data.get("external_ids", {})
    for name in ("imdb", "tvdb"):
        if external.get(f"{name}_id"):
            fields["provider_ids"][name] = str(external[f"{name}_id"])
    result.fields = {key: value for key, value in fields.items() if value is not None}
    result.provenance = {key: {"source": "tmdb", "locale": None, "requested_locale": locale} for key in result.fields}
    translations = data.get("translations", {}).get("translations", [])
    if translations:

        def translation_locale(row: dict[str, Any]) -> str:
            return "-".join(filter(None, [row.get("iso_639_1"), row.get("iso_3166_1")]))

        # A blank regional title can mean TMDB intentionally uses the original.
        # Keep the main title rather than borrowing a different region's title.
        exact = [row for row in translations if translation_locale(row) == locale]
        descriptions = [
            row
            for requested in [locale, locale.split("-", maxsplit=1)[0], "en-US", "en"]
            for row in translations
            if requested in {translation_locale(row), row.get("iso_639_1")}
        ]
        for name in ("title", "overview", "tagline"):
            source_name = "name" if name == "title" and kind != "movie" else name
            candidates = exact if name == "title" else descriptions
            match = next((row for row in candidates if clean_title(row.get("data", {}).get(source_name))), None)
            if match:
                result.fields[name] = (
                    clean_title(match["data"][source_name]) if name == "title" else match["data"][source_name]
                )
                result.provenance.setdefault(name, {"source": "tmdb"})["locale"] = translation_locale(match)
    if not result.fields["title"] and (original := clean_title(fields.get("original_title"))):
        result.fields["title"] = original
        result.provenance["title"]["locale"] = fields.get("original_language")
    for role, field in (("poster", "poster_path"), ("backdrop", "backdrop_path")):
        if url := image_url(data.get(field)):
            result.artwork[role] = url
    if kind == "episode" and (url := image_url(data.get("still_path"))):
        result.artwork["backdrop"] = url
    return result
