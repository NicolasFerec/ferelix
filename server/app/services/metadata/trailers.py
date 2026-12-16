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


def item_trailer(item: MediaItem) -> TrailerSchema | None:
    data = (item.provider_data or {}).get("trailer") or {}
    tmdb_id = (item.provider_ids or {}).get("tmdb")
    if not tmdb_id or data.get("tmdb") != tmdb_id or data.get("locale") != item.metadata_locale:
        return None
    site, key = data.get("site"), data.get("key")
    if not isinstance(site, str) or not isinstance(key, str) or not supported(site, key):
        return None
    _, link, embed = _HOSTS[site]
    return TrailerSchema(
        site=site,
        language=data.get("language"),
        url=link.format(key=key),
        embed_url=embed.format(key=key) if embed else None,
    )


def select_trailer(rows: list[dict[str, Any]], locale: str) -> dict[str, str]:
    """Keep only a host and validated video ID. An empty result clears a withdrawn trailer."""
    language, _, country = locale.partition("-")
    best = {}
    rank = ()
    for row in rows:
        if not isinstance(row, dict) or row.get("type") != "Trailer":
            continue
        site, key = row.get("site"), row.get("key")
        if not isinstance(site, str) or not isinstance(key, str) or not supported(site, key):
            continue
        lang = row.get("iso_639_1")
        if lang not in (language, "en"):
            continue
        priority = (
            lang == language,
            bool(country) and row.get("iso_3166_1") == country,
            row.get("official") is True,
            str(row.get("published_at") or ""),
        )
        if priority > rank:
            best = {"site": site, "key": key, "language": lang}
            rank = priority
    return best
