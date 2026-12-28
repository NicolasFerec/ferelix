"""Parse release names without treating encoding dates as release years."""

import json
import re
import subprocess
from datetime import date
from pathlib import Path

from app.services import background_process
from app.services.scan_workers import BACKGROUND_PREFIX

EPISODES = re.compile(r"(?i)(?<![a-z0-9])S(\d{1,3})[ ._-]*E(\d{1,4})(?:[ ._-]*(?:E|-E?)(\d{1,4}))?")
_ABSOLUTE = re.compile(
    r"(?:^|\s+-\s+|\bep(?:isode)?[ ._-]*|[ ._]+(?=\d{3,4}(?:v\d+)?$))(\d{1,4})(?:v\d+)?(?=$|\s|\[)", re.IGNORECASE
)
_YEAR = re.compile(r"(?:^|[ ._(\[])((?:19|20)\d{2})(?=$|[ ._)\]])")
_PROVIDER_ID = re.compile(r"(?i)[\[{](tmdb|imdb)(?:id)?[=:-]([a-z0-9]+)[\]}]")
_RELEASE_LANGUAGE = re.compile(r"(?i)^[ ._-]+(?:multi|vff|vfq|vostfr|truefrench|french|dual[ ._-]audio)\b")
_RELEASE_SUFFIX = re.compile(
    r"(?i)(?:^|[ ._-])(?:2160p|1080p|720p|480p|bluray|bdrip|webrip|web-dl|hdtv|x26[45]|h26[45]|hevc)\b.*$"
)


def parse_name(value: str) -> tuple[str, int | None, dict[str, str]]:
    provider_ids = {match[0].lower(): match[1] for match in _PROVIDER_ID.findall(value)}
    value = _PROVIDER_ID.sub("", value)
    value = _RELEASE_SUFFIX.sub("", value).strip() or value.strip()
    years = [
        m
        for m in _YEAR.finditer(value)
        if value[: m.start()].strip(" ._-")
        and (m[0][0] in "([" or not value[m.end() :].strip(" ._-)]") or _RELEASE_LANGUAGE.match(value[m.end() :]))
        and int(m[1]) <= date.today().year + 2
    ]
    year = years[-1] if years else None
    title = value[: year.start()] if year else value
    title = re.sub(r"[._]+", " ", title).strip(" -_()[]")
    return title or value, int(year[1]) if year else None, provider_ids


def clean_release_name(value: str) -> str:
    # Preserve bracketed provider IDs and release years.
    value = re.sub(r"^\[(?!\d{4}\]|(?:tmdb|imdb))[^\]]+\]\s*(?=\S)", "", value, flags=re.IGNORECASE)
    return re.sub(
        r"\s*\[(?:[0-9a-f]{8}|[^\]]*(?:\d{3,4}p|x26[45]|HEVC|BluRay)[^\]]*)\]", "", value, flags=re.IGNORECASE
    ).strip()


# Older discovery records have lost the closing bracket. Only interpret
# explicit, delimited region tags, never the last word of e.g. "This Is Us".
_SERIES_REGION = re.compile(r"(?i)\s*[(\[]([a-z]{2}|USA|GBR|FRA|United States|United Kingdom|France)[)\]]?\s*$")
_COUNTRY_ALIASES = {
    "UK": "GB",
    "GBR": "GB",
    "UNITED KINGDOM": "GB",
    "USA": "US",
    "UNITED STATES": "US",
    "FRA": "FR",
    "FRANCE": "FR",
}


def split_series_country(value: str) -> tuple[str, str | None]:
    match = _SERIES_REGION.search(value)
    if not match or not value[: match.start()].strip(" ._-"):
        return value, None
    code = match[1].upper()
    return value[: match.start()].strip(" ._-"), _COUNTRY_ALIASES.get(code, code)


def parse_series_name(value: str) -> tuple[str, int | None, dict[str, str]]:
    # Keep the region in the local identity, including when it follows the year.
    base, country = split_series_country(value)
    title, year, ids = parse_name(base)
    title, before_year = split_series_country(title)
    country = country or before_year
    return (f"{title} ({country})" if country else title), year, ids


def literal_title(source: str, title: str, year: int | None, *, series: bool = False) -> str | None:
    """Only reconstruct a bare number actually present in the original release name."""
    if not year or not title:
        return None
    raw = _PROVIDER_ID.sub("", clean_release_name(source)).strip()
    raw = _RELEASE_SUFFIX.sub("", raw).strip(" ._-")
    if series:
        raw, _ = split_series_country(raw)
    match = next(
        (
            m
            for m in _YEAR.finditer(raw)
            if int(m[1]) == year and (not raw[m.end() :].strip(" ._-") or _RELEASE_LANGUAGE.match(raw[m.end() :]))
        ),
        None,
    )
    if not match or match[0][0] in "([":
        return None
    prefix = raw[: match.start()].strip(" ._-")
    if series:
        prefix, _ = split_series_country(prefix)
    if re.sub(r"[._]+", " ", prefix).casefold() != title.casefold():
        return None
    return f"{title} {year}"


def movie_literal(path: Path, root: Path, title: str, year: int | None, *, bare_only: bool = False) -> str | None:
    """Explicit dates in either matching source take precedence over a bare suffix."""
    sources = [path.stem]
    if path.parent != root and path.is_relative_to(root):
        sources.append(path.parent.name)
    literal = None
    bare = False
    for source in sources:
        name, date_hint, _ = parse_name(clean_release_name(source))
        if date_hint == year and name.casefold() == title.casefold():
            bare |= source.rstrip(" ._-").endswith(str(year))
            literal = literal_title(source, title, year)
            if not literal:
                return None
    return literal if bare or not bare_only else None


def series_source(directory: str | None, library_paths: list[str], episode: Path | None) -> str | None:
    """Recover the name for older scans of episodes stored directly at the library root."""
    if directory and Path(directory) not in map(Path, library_paths):
        return directory
    if episode and (match := EPISODES.search(episode.stem)):
        return episode.stem[: match.start()].strip(" ._-")
    return None


def numeric_title(title: str) -> bool:
    return bool(re.search(r"(?:^|\s)\d{4}$", title))


def absolute_episode(value: str) -> tuple[str, int | None]:
    clean = clean_release_name(value)
    if EPISODES.search(clean):
        return clean, None
    clean = _RELEASE_SUFFIX.sub("", clean).rstrip(" ._-")
    match = _ABSOLUTE.search(clean)
    if not match or not int(match[1]) or 1900 <= int(match[1]) <= 2099:
        return clean, None
    if re.match(r"\s*-\s*\d+(?:\s|$)", clean[match.end() :]):
        return clean, None
    if re.search(r"(?i)\b(?:OVA|OAD|SP|Special|NCOP|NCED|OP|ED)[ ._-]*$", clean[: match.start()]):
        return clean, None
    return clean[: match.start()].strip(" ._-"), int(match[1])


def movie_name(path: Path, root: Path) -> tuple[str, int | None, dict[str, str]]:
    title, year, ids = parse_name(clean_release_name(path.stem))
    if path.parent != root and path.is_relative_to(root):
        folder, folder_year, folder_ids = parse_name(clean_release_name(path.parent.name))
        if folder.casefold() == title.casefold():
            year = year or folder_year
            if year == folder_year or not folder_year:
                ids = {**folder_ids, **ids}
    return title, year, ids


def tag_year(path: Path) -> int | None:
    if not path.is_file():
        return None
    try:
        result = background_process.run(
            [
                *BACKGROUND_PREFIX,
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format_tags=date,year,release_date,date_released,originaldate",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            check=True,
            timeout=15,
        )
        tags = json.loads(result.stdout).get("format", {}).get("tags", {})
    except OSError, ValueError, subprocess.SubprocessError:
        return None
    years = {
        int(m[1])
        for key, value in tags.items()
        if key.lower() in {"date", "year", "release_date", "date_released", "originaldate"}
        and (m := re.match(r"^((?:19|20)\d{2})\b", value))
        and int(m[1]) <= date.today().year + 2
    }
    return years.pop() if len(years) == 1 else None
