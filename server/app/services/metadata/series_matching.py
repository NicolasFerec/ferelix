"""Conservative series identification from local names and TMDB episode evidence."""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app.services.media_names import EPISODES, clean_release_name, literal_title, numeric_title, split_series_country

from .types import IdentificationRequired, parse_date, positive_id

if TYPE_CHECKING:
    from .providers import TMDB

type Coordinates = tuple[int, int]
type Durations = dict[Coordinates, float]


def series_query(title: str, year: int | None, directory: str | None) -> tuple[str, str | None, str | None]:
    """Return the query, required origin and possible title with a literal trailing number."""
    raw = clean_release_name(Path(directory).name) if directory else ""
    source = raw
    raw = re.sub(r"[ ._-]*[(\[]\d{4}[)\]]$", "", raw)
    _, folder_country = split_series_country(raw)
    title, title_country = split_series_country(title)
    if folder_country and title_country and folder_country != title_country:
        raise IdentificationRequired("Conflicting series countries")
    origin = folder_country or title_country
    if origin and year:
        title = re.sub(rf"[ ._-]*[(\[]{year}[)\]]?$", "", title)
    literal = literal_title(source, title, year, series=True)
    return title, origin, literal


def _key(name: str) -> str:
    folded = unicodedata.normalize("NFKD", name.casefold().replace("œ", "oe").replace("&", " and "))
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in folded if not unicodedata.combining(c))))


def _similarity(title: str, name: str) -> int:
    left, right = _key(title), _key(name)
    if not left or not right:
        return 0
    if left == right or left.replace(" ", "") == right.replace(" ", ""):
        return 50
    if re.search(r":|\s[-\u2013\u2014]\s", name) and _key(re.split(r":|\s[-\u2013\u2014]\s", name)[0]) == left:
        return 40
    if min(len(left), len(right)) >= 8 and SequenceMatcher(None, left, right).ratio() >= 0.9:
        return 32
    return 0


@dataclass
class Candidate:
    identifier: str
    names: set[str] = field(default_factory=set)
    countries: set[str] = field(default_factory=set)
    year: int | None = None
    votes: int = 0
    details: dict[str, Any] | None = None
    incompatible: bool = False

    async def load_details(self, tmdb: TMDB, locale: str) -> dict[str, Any]:
        if self.details is not None:
            return self.details
        details = await tmdb.series_evidence(self.identifier, locale)
        self.add(details)
        self.names.update(
            row["title"] for row in details.get("alternative_titles", {}).get("results", []) if row.get("title")
        )
        self.names.update(
            tr["data"]["name"]
            for tr in details.get("translations", {}).get("translations", [])
            if tr.get("data", {}).get("name")
        )
        self.details = details
        return details

    def add(self, data: dict[str, Any]) -> None:
        self.names.update(filter(None, (data.get("name"), data.get("original_name"))))
        self.countries.update(data.get("origin_country") or [])
        if released := parse_date(data.get("first_air_date")):
            self.year = released.year
        self.votes = max(self.votes, data.get("vote_count") or 0)

    def title_score(self, title: str) -> int:
        return max((_similarity(title, name) for name in self.names), default=0)


async def _search(tmdb: TMDB, title: str, locale: str, year: int | None) -> list[Candidate]:
    found: dict[str, Candidate] = {}
    filters: dict[str, Any] = {"first_air_date_year": year} if year else {}
    for language in [locale] if locale.lower().startswith("en") else [locale, "en-US"]:
        response = await tmdb.get(
            "search/tv",
            query=title,
            language=language,
            include_adult="false",
            **filters,
        )
        for row in response.get("results", [])[:20]:
            identifier = positive_id(str(row["id"]))
            found.setdefault(identifier, Candidate(identifier)).add(row)
    return list(found.values())


def _episode_name(path: Path, coords: Coordinates) -> str:
    match = EPISODES.search(path.stem)
    if not match or match[3] or (int(match[1]), int(match[2])) != coords:
        return ""
    suffix = clean_release_name(path.stem[match.end() :])
    return _key(re.split(r"(?i)\b(?:MULTI|VOSTFR|1080p|720p|2160p|WEB-DL|BluRay)\b", suffix)[0])


async def _episode_score(
    tmdb: TMDB,
    candidate: Candidate,
    details: dict,
    locale: str,
    files: dict[Coordinates, Path],
    durations: Durations,
    *,
    strict: bool,
    require_evidence: bool,
) -> int:
    names = {coord: _episode_name(path, coord) for coord, path in files.items() if coord[0] > 0}
    if not names:
        return -25 if require_evidence else 0
    counts = {s["season_number"]: s.get("episode_count") for s in details.get("seasons", [])}
    if counts and any(s not in counts or (counts[s] and n > counts[s]) for s, n in names):
        candidate.incompatible = True
        # A different cut may still share complete seasons with this series.
        names = {k: v for k, v in names.items() if k[0] in counts and k[1] <= (counts[k[0]] or 0)}
        if not names:
            return -25
    matched: set[str] = set()
    close = far = 0
    # Sample up to two seasons. Never fetch the whole show for each homonym.
    seasons = Counter(s for s, _ in sorted(names))
    sample = seasons.most_common(2) if durations or any(names.values()) else []
    for season, _ in sample:
        season_data = await tmdb.get(
            f"tv/{candidate.identifier}/season/{season}", language=locale, append_to_response="translations"
        )
        episodes = season_data.get("episodes", [])
        if not locale.lower().startswith("en") and any(
            names.get((season, ep["episode_number"])) and not ep.get("translations") for ep in episodes
        ):
            english = await tmdb.get(
                f"tv/{candidate.identifier}/season/{season}", language="en-US", append_to_response="translations"
            )
            english_names = {ep["episode_number"]: ep.get("name") for ep in english.get("episodes", [])}
        else:
            english_names = {}
        for ep in episodes:
            coord = (season, ep["episode_number"])
            if coord not in names:
                continue
            label = names[coord]
            translations = ep.get("translations", {}).get("translations", [])
            titles = [ep.get("name"), english_names.get(coord[1]), *(tr["data"].get("name") for tr in translations)]
            if (
                label
                and not re.fullmatch(r"episode \d+|pilot|pilote|tba", label)
                and any(label == _key(t) for t in titles if t)
            ):
                matched.add(label)
            minutes = ep.get("runtime")
            if minutes and (seconds := durations.get(coord)):
                difference = abs(minutes * 60 - seconds)
                close += difference <= max(90, minutes * 4)
                far += difference > max(300, minutes * 12)
        if len(matched) >= 2 or (close >= 3 and not far):
            break
    complete = sum(counts.get(s) == n and n >= 3 for s, n in seasons.items())
    structure = 18 if complete >= 2 else 6 if counts and len(names) >= 3 else 0
    runtime = 16 if close >= 3 and close > 2 * far else -16 if far >= 2 and far > close else 0
    if complete == 1 and len(names) == 3 and close >= 2 and not far:
        runtime = max(runtime, 12)
    if candidate.incompatible and not (len(matched) >= 2 or (complete and close >= 3 and not far)):
        return -25
    if strict and far > close:
        return -25
    if require_evidence and not matched and runtime <= 0:
        return -25
    return 15 * min(2, len(matched)) + structure + runtime


async def _numeric_candidates(
    tmdb: TMDB, title: str, literal: str, locale: str, year: int, origin: str | None
) -> tuple[str, int | None, list[Candidate]]:
    # Keep both interpretations until we know whether they refer to different works.
    full = await _search(tmdb, literal, locale, None)
    candidates = await _search(tmdb, title, locale, year)
    exact_full = [c for c in full if c.title_score(literal) == 50]
    if origin:
        exact_full = [c for c in exact_full if not c.countries or origin in c.countries]
        candidates = [c for c in candidates if not c.countries or origin in c.countries]
    candidates = [c for c in candidates if not c.year or c.year == year]
    # As in the regular search, inspect the top results for aliases missing from search rows.
    candidates.sort(key=lambda c: c.title_score(title), reverse=True)
    for candidate in candidates[:3]:
        if candidate.title_score(title) < 50 or not candidate.year:
            await candidate.load_details(tmdb, locale)
    dated = [c for c in candidates if c.title_score(title) == 50 and c.year == year]
    if exact_full:
        if dated and {c.identifier for c in dated + exact_full} != {exact_full[0].identifier}:
            raise IdentificationRequired("Both the full series title and the dated title match")
        return literal, None, exact_full
    if not dated:
        # A different premiere year needs independent episode evidence.
        return title, None, [c for c in await _search(tmdb, title, locale, None) if c.title_score(title) == 50]
    return title, year, dated


def _variants(title: str, files: dict[Coordinates, Path]) -> list[str]:
    prefixes: Counter[str] = Counter()
    for path in set(files.values()):
        if match := EPISODES.search(path.stem):
            prefix = clean_release_name(path.stem[: match.start()]).strip(" ._-")
            if prefix:
                prefixes[re.sub(r"[._]+", " ", prefix)] += 1
    choices = [re.sub(r"(?<=[a-zA-Z])!(?=[a-zA-Z])", "i", title)]
    if prefixes:
        alias, count = prefixes.most_common(1)[0]
        if count >= 2 and count * 2 > sum(prefixes.values()):
            choices.append(alias)
    if "," in title and len(title.partition(",")[0]) >= 8:
        choices.append(title.partition(",")[0])
    return list(dict.fromkeys(q for q in choices if _key(q) != _key(title)))[:2]


async def _rank(
    tmdb: TMDB,
    title: str,
    locale: str,
    year: int | None,
    origin: str | None,
    literal: str | None,
    candidates: list[Candidate],
    files: dict[Coordinates, Path],
    durations: Durations,
    adjacent: int | None = None,
    *,
    alias: bool = False,
) -> str | None:
    if origin:
        candidates = [c for c in candidates if not c.countries or origin in c.countries]
    candidates = [c for c in candidates if not year or not c.year or c.year == year]
    candidates.sort(key=lambda c: c.title_score(title), reverse=True)
    if sum(c.title_score(title) == 50 for c in candidates) > 8:
        raise IdentificationRequired("Too many series with the same title")
    broadened = bool(literal and not year and title != literal)
    numeric = not broadened and not year and numeric_title(title)
    scores = []
    for candidate in candidates[:8]:
        details = await candidate.load_details(tmdb, locale)
        if origin and origin not in (details.get("origin_country") or candidate.countries):
            continue
        if year and candidate.year != year:
            continue
        similarity = candidate.title_score(title)
        if not similarity or (
            adjacent and (similarity != 50 or not candidate.year or abs(candidate.year - adjacent) != 1)
        ):
            continue
        score = similarity + (24 if year else 0) + (18 if origin else 0)
        if alias or adjacent or broadened or (files and (numeric or literal or len(candidates) > 1 or score < 68)):
            evidence = await _episode_score(
                tmdb,
                candidate,
                details,
                locale,
                files,
                durations,
                strict=bool(adjacent or numeric or literal),
                require_evidence=broadened,
            )
            if (alias and evidence < 18) or (adjacent and evidence < 30):
                continue
            if (numeric or literal or candidate.incompatible) and evidence < 0:
                continue
            score += evidence
        if not adjacent and numeric and similarity == 50 and len(candidates) == 1:
            score = max(score, 68)
        # Popularity cannot resolve a tie or turn an unsupported match into a winner alone.
        scores.append((score, min(3, len(str(candidate.votes)) - 1), candidate.identifier))
    scores.sort(reverse=True)
    if not scores or scores[0][0] < 68:
        return None
    if len(scores) > 1 and scores[0][0] + scores[0][1] - scores[1][0] - scores[1][1] < 12:
        raise IdentificationRequired("Multiple series match the available evidence")
    return scores[0][2]


async def identify_series(
    tmdb: TMDB,
    title: str,
    locale: str,
    year: int | None,
    files: dict[Coordinates, Path],
    durations: Durations,
    directory: str | None = None,
) -> str:
    title, origin, literal = series_query(title, year, directory)
    if not _key(title):
        raise IdentificationRequired("A series title is required")

    if literal and year:
        title, year, candidates = await _numeric_candidates(tmdb, title, literal, locale, year, origin)
    else:
        candidates = await _search(tmdb, title, locale, year)
    winner = await _rank(tmdb, title, locale, year, origin, literal, candidates, files, durations)
    if winner:
        return winner
    if any(c.incompatible for c in candidates):
        raise IdentificationRequired("Episode numbering conflicts with series candidates")
    if not literal and not candidates:
        alternatives = set()
        for alias in _variants(title, files):
            rows = await _search(tmdb, alias, locale, year)
            if match := await _rank(tmdb, alias, locale, year, origin, None, rows, files, durations, alias=True):
                alternatives.add(match)
        if year and files:
            rows = await _search(tmdb, title, locale, None)
            if match := await _rank(tmdb, title, locale, None, origin, None, rows, files, durations, year):
                alternatives.add(match)
        if len(alternatives) == 1:
            return alternatives.pop()
        if alternatives:
            raise IdentificationRequired("Multiple series match the available evidence")
        raise IdentificationRequired(
            "No result for the series title and year" if year else "No result for the series title"
        )
    if origin and not any(origin in c.countries for c in candidates):
        raise IdentificationRequired("No confirmed series for this country")
    raise IdentificationRequired("Insufficient series evidence")
