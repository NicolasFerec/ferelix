"""Credit portraits are requested only by viewers of the detail page."""

import hashlib
import re
from typing import Any

_TMDB = re.compile(r"https://image\.tmdb\.org/t/p/(?:w\d+|h\d+|original)/([a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp))")
_ANIDB = re.compile(r"https://cdn\.anidb\.net/images/main/[a-zA-Z0-9_-]+\.(?:jpg|jpeg|png|webp)")


def portrait_source(value: Any) -> str | None:
    if isinstance(value, str):
        if match := _TMDB.fullmatch(value):
            return f"https://image.tmdb.org/t/p/w185/{match[1]}"
        if _ANIDB.fullmatch(value):
            return value
    return None


def portrait_key(source: str) -> str:
    return hashlib.sha256(source.encode()).hexdigest()


def detail_credits(item_id: int, credits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for credit in credits:
        row = dict(credit)
        row.pop("portrait_url", None)
        if source := portrait_source(row.pop("portrait", None)):
            row["portrait_url"] = f"/api/v1/items/{item_id}/portraits/{portrait_key(source)}"
        rows.append(row)
    return rows
