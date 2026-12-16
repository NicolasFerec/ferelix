"""Resolve provider IDs locally. Never fetch or embed arbitrary metadata URLs."""

import re
from typing import Any

from app.models.metadata import MediaItem, TrailerSchema

# Host name -> validated ID, public link for native clients, optional web player.
_HOSTS: dict[str, tuple[str, str, str | None]] = {
    "YouTube": (
        r"[a-zA-Z0-9_-]{11}",
        "https://www.youtube.com/watch?v={key}",
        "https://www.youtube-nocookie.com/embed/{key}?autoplay=1&playsinline=1",
    ),
    "Vimeo": (
        r"[0-9]{1,12}",
        "https://vimeo.com/{key}",
        "https://player.vimeo.com/video/{key}?autoplay=1&dnt=1",
    ),
}


def supported(site: str, key: str) -> bool:
    return site in _HOSTS and re.fullmatch(_HOSTS[site][0], key) is not None


def item_trailers(item: MediaItem) -> list[TrailerSchema]:
    provider = item.provider_data or {}
    data = provider.get("trailers") or provider.get("trailer") or {}
    tmdb_id = (item.provider_ids or {}).get("tmdb")
    if not tmdb_id or data.get("tmdb") != tmdb_id or data.get("locale") != item.metadata_locale:
        return []
    return resolve_trailers(data.get("videos", [data]))


def resolve_trailers(videos: list[dict[str, Any]]) -> list[TrailerSchema]:
    results = []
    for video in videos:
        site, key = video.get("site"), video.get("key")
        if not isinstance(site, str) or not isinstance(key, str) or not supported(site, key):
            continue
        _, link, embed = _HOSTS[site]
        results.append(
            TrailerSchema(
                site=site,
                kind=video.get("kind", "Trailer"),
                language=video.get("language"),
                url=link.format(key=key),
                embed_url=embed.format(key=key) if embed else None,
            )
        )
    return results


def select_trailers(rows: list[dict[str, Any]], locale: str) -> list[dict[str, str]]:
    """Rank actual trailers first, then teasers. Only retain validated host IDs."""
    language, _, country = locale.partition("-")
    ranked = []
    for row in rows:
        if not isinstance(row, dict) or row.get("type") not in ("Trailer", "Teaser"):
            continue
        site, key = row.get("site"), row.get("key")
        if not isinstance(site, str) or not isinstance(key, str) or not supported(site, key):
            continue
        lang = row.get("iso_639_1")
        if lang not in (language, "en"):
            continue
        priority = (
            row["type"] == "Trailer",
            lang == language,
            bool(country) and row.get("iso_3166_1") == country,
            row.get("official") is True,
            str(row.get("published_at") or ""),
        )
        ranked.append((priority, {"site": site, "key": key, "language": lang, "kind": row["type"]}))
    unique = {}
    for _, video in sorted(ranked, key=lambda pair: pair[0], reverse=True):
        unique.setdefault((video["site"], video["key"]), video)
    return list(unique.values())
