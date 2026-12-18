"""Provider-neutral metadata. Providers propose changes; only the merge service writes them."""

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any


class MetadataConflict(ValueError):
    """An administrator or another job changed this item in the meantime."""


class ProviderUnavailable(RuntimeError):
    """A provider is unconfigured, temporarily unavailable, or refusing requests."""


class ProviderPaused(ProviderUnavailable):
    """Retry at the provider deadline without charging an ordinary failure."""

    def __init__(self, retry_at: datetime):
        self.retry_at = retry_at
        super().__init__(f"TMDB requests paused until {retry_at.isoformat()} UTC")


class IdentificationRequired(ValueError):
    """The available evidence does not identify one work unambiguously."""


@dataclass
class MatchCandidate:
    provider: str
    provider_id: str
    kind: str
    title: str
    original_title: str = ""
    year: int | None = None
    overview: str = ""
    poster_url: str | None = None
    directors: list[str] = field(default_factory=list)
    creators: list[str] = field(default_factory=list)
    runtime: int | None = None


@dataclass
class MetadataProposal:
    kind: str
    fields: dict[str, Any] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    children: list[MetadataProposal] = field(default_factory=list)
    artwork: dict[str, str] = field(default_factory=dict)
    locked_fields: list[str] = field(default_factory=list)
    locked: bool = False
    hierarchy_complete: bool = False
    order_confirmed: bool = False
    collection: MetadataProposal | None = None
    prepared_artwork: dict[str, tuple[str, str, str]] = field(default_factory=dict)
    artwork_errors: list[str] = field(default_factory=list)
    artwork_retry_at: datetime | None = None
    series_status: str | None = None
    episode_air_dates: list[date] = field(default_factory=list)
    tmdb_score: float | None = None
    tmdb_vote_count: int | None = None
    trailers: list[dict[str, str]] | None = None
    certifications: dict[str, str] | None = None
    deferred_role: str = "backdrop"
    deferred_still: str | None = None
    internal_export: bool = False
    origins: list[str] = field(default_factory=list)
    issue: str | None = None
    episode_order: str | None = None
    release_year: int | None = None
    artwork_base: Path | None = None


EDITABLE_FIELDS = frozenset({
    "title",
    "original_title",
    "sort_title",
    "overview",
    "tagline",
    "original_language",
    "release_date",
    "season_number",
    "episode_number",
    "aliases",
    "genres",
    "keywords",
    "credits",
    "studios",
    "countries",
    "provider_ids",
    "metadata_locale",
})
LOCKABLE_FIELDS = EDITABLE_FIELDS | {"poster", "backdrop", "collections"}


def parse_date(value: Any) -> date | None:
    """Invalid or unknown provider dates remain unknown."""
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def positive_id(value: str) -> str:
    if not value.isascii() or not value.isdecimal() or int(value) <= 0:
        raise ValueError("A positive provider identifier is required")
    return str(int(value))
