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


def credit_group(credit: dict[str, Any]) -> str | None:
    """Also recognize credits imported before explicit cast and director groups."""
    if credit.get("group") == "cast" or credit.get("department") == "Acting":
        return "cast"
    if (credit.get("job") or credit.get("role")) == "Director":
        return "director"
    if credit.get("group") or credit.get("department") or credit.get("job") or credit.get("source") == "anidb":
        return None
    return "cast"


def detail_credits(item_id: int, credits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for credit in credits:
        group = credit_group(credit)
        if not group:
            continue
        row = dict(credit, group=group)
        row.pop("portrait_url", None)
        if source := portrait_source(row.pop("portrait", None)):
            row["portrait_url"] = f"/api/v1/items/{item_id}/portraits/{portrait_key(source)}"
        rows.append(row)
    return rows
