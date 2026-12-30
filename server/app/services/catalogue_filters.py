"""Title-level criteria shared by browsing, alphabet navigation and dynamic rows."""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, Json, model_validator
from sqlalchemy import ColumnElement, Integer, and_, case, cast, func, or_, select, true, union_all
from sqlalchemy.orm import aliased

from app.models import AudioTrack, MediaFile, MediaItem, MediaItemFile, MediaView, UserItemState, VideoTrack
from app.services.catalogue_rules import CatalogueGroup
from app.services.remote_members import released_references
from app.services.titles import sort_title_sql

LibrarySort = Literal[
    "random",
    "title",
    "title_desc",
    "added",
    "added_asc",
    "release",
    "release_asc",
    "bitrate",
    "bitrate_asc",
    "resolution",
    "resolution_asc",
    "duration",
    "duration_asc",
    "score",
    "score_asc",
]

title = func.ferelix_search_key(sort_title_sql)
_initial = func.substr(title, 1, 1)
letter = case((_initial.between("a", "z"), func.upper(_initial)), else_="#")
genre_rows = func.json_each(MediaItem.genres).table_valued("value", "type")
genre_name = case(
    (genre_rows.c.type == "object", func.json_extract(genre_rows.c.value, "$.name")), else_=genre_rows.c.value
)


CatalogueFacet = Literal["genre", "year", "decade", "director", "actor", "technology"]
release_year = cast(
    func.coalesce(func.strftime("%Y", MediaItem.release_date), MediaItem.provider_data["year"].as_integer()), Integer
)
credit_rows = func.json_each(MediaItem.credits).table_valued("value", "type")
credit_name = func.json_extract(credit_rows.c.value, "$.name")


def credit_role(role: str, rows=credit_rows):
    entry = rows.c.value
    group = func.json_extract(entry, "$.group")
    job = func.coalesce(func.json_extract(entry, "$.job"), func.json_extract(entry, "$.role"))
    department = func.json_extract(entry, "$.department")
    actor = or_(
        group == "cast",
        department == "Acting",
        and_(
            group.is_(None),
            department.is_(None),
            func.json_extract(entry, "$.job").is_(None),
            func.coalesce(job, "") != "Director",
            func.coalesce(func.json_extract(entry, "$.source"), "") != "anidb",
        ),
    )
    director = or_(group == "director", job == "Director")
    return and_(rows.c.type == "object", director if role == "director" else actor)


def track_technologies(library_id: int | None):
    """Match the exact edition in scope, grouping episodes under their series."""
    from app.services.catalogue import visible_media_filter

    leaf = aliased(MediaItem)
    audio = func.ferelix_audio_tags(AudioTrack.codec, AudioTrack.profile)
    video = func.ferelix_video_tags(
        VideoTrack.dv_profile,
        VideoTrack.codec_tag,
        VideoTrack.profile,
        VideoTrack.hdr10_plus,
        VideoTrack.color_transfer,
        VideoTrack.bit_depth,
        VideoTrack.color_primaries,
    )
    queries = []
    for model, tags in ((AudioTrack, audio), (VideoTrack, video)):
        values = func.json_each(tags).table_valued("value")
        queries.append(
            select(func.coalesce(leaf.series_id, leaf.id).label("title_id"), values.c.value.label("name"))
            .select_from(model)
            .join(MediaFile, MediaFile.id == model.media_file_id)
            .join(MediaItemFile, MediaItemFile.media_file_id == MediaFile.id)
            .join(leaf, leaf.id == MediaItemFile.item_id)
            .join(values, true())
            .where(leaf.kind.in_(("movie", "episode")), visible_media_filter(library_id))
        )
    return union_all(*queries).subquery()


def duplicate_titles(library_id: int | None):
    """Count active local copies, grouping episodes individually rather than counting a show's episodes."""
    from app.services.catalogue import visible_media_filter

    leaf = aliased(MediaItem)
    copies = (
        select(
            leaf.id.label("id"),
            leaf.series_id.label("series"),
            leaf.kind.label("kind"),
            leaf.provider_ids["tmdb"].as_string().label("tmdb"),
            func.count().label("copies"),
        )
        .join(MediaItemFile, MediaItemFile.item_id == leaf.id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(leaf.kind.in_(("movie", "episode")), visible_media_filter(library_id))
        .group_by(leaf.id)
        .cte()
    )
    repeated = (
        select(copies.c.tmdb)
        .where(copies.c.kind == "movie", copies.c.tmdb != "")
        .group_by(copies.c.tmdb)
        .having(func.count() > 1)
    )
    return or_(
        MediaItem.id.in_(select(copies.c.id).where(copies.c.copies > 1)),
        and_(
            MediaItem.kind == "movie",
            MediaItem.provider_ids["tmdb"].as_string().in_(repeated),
            MediaItem.id.in_(select(copies.c.id)),
        ),
        and_(MediaItem.kind == "series", MediaItem.id.in_(select(copies.c.series).where(copies.c.copies > 1))),
    )


def _title_metric(sort: LibrarySort):
    if sort in ("added", "added_asc"):
        added = func.coalesce(MediaItem.first_available_at, MediaItem.created_at)
        episode = aliased(MediaItem)
        latest_episode = (
            select(func.max(episode.first_available_at))
            # Probe one series per title. Otherwise SQLite can walk the entire
            # episode kind index for every series before ANALYZE has run.
            .where(episode.series_id == MediaItem.id, func.likely(episode.kind == "episode"))
            .scalar_subquery()
        )
        added = case((MediaItem.kind == "series", func.coalesce(latest_episode, added)), else_=added)
        return added
    if sort in ("score", "score_asc"):
        return tmdb_score()
    if sort in ("release", "release_asc"):
        return MediaItem.release_date
    return None


def _resolution():
    # Keep widescreen crops in their original tier (e.g. 3840x1600 is UHD).
    height = func.max(func.coalesce(MediaFile.height, 0), func.coalesce(MediaFile.width, 0) * 9.0 / 16)
    return case(
        (height >= 3240, 4320),
        (height >= 1800, 2160),
        (height >= 1260, 1440),
        (height >= 900, 1080),
        (height >= 600, 720),
        (height >= 420, 480),
        (height > 0, 360),
    )


def edition_order():
    """Use the same edition for duration sorting and the card's play action."""
    return MediaView.resume_active.desc().nullslast(), MediaView.last_viewed_at.desc().nullslast(), MediaFile.id


def _file_metrics(sort: LibrarySort, library_id: int | None, user_id: int):
    from app.services.catalogue import visible_media_filter

    leaf = aliased(MediaItem)
    title_id = func.coalesce(leaf.series_id, leaf.id)
    files = (
        select(title_id.label("title_id"))
        .select_from(leaf)
        .join(MediaItemFile, MediaItemFile.item_id == leaf.id)
        .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        .where(visible_media_filter(library_id))
    )
    if sort in ("duration", "duration_asc"):
        duration = func.coalesce(func.nullif(MediaView.duration_seconds, 0), MediaFile.duration)
        editions = (
            files
            .outerjoin(MediaView, and_(MediaView.media_file_id == MediaFile.id, MediaView.user_id == user_id))
            .add_columns(
                MediaFile.id.label("file_id"),
                duration.label("duration"),
                func.row_number().over(partition_by=leaf.id, order_by=edition_order()).label("rank"),
            )
            .subquery()
        )
        # Multiple episodes can share one physical file. Count that file once.
        chosen = (
            select(editions.c.title_id, editions.c.file_id, editions.c.duration)
            .where(editions.c.rank == 1, editions.c.duration > 0)
            .distinct()
            .subquery()
        )
        return (
            select(chosen.c.title_id, func.sum(chosen.c.duration).label("metric"))
            .group_by(chosen.c.title_id)
            .subquery()
        )
    if sort in ("resolution", "resolution_asc"):
        metric = _resolution()
    else:
        metric = MediaFile.bitrate
        files = files.where(MediaFile.bitrate > 0)
    return files.add_columns(func.max(metric).label("metric")).group_by(title_id).subquery()


def catalogue_order(query, sort: LibrarySort, library_id: int | None, user_id: int, seed: int = 0):
    """Build the ordering and caption together. Aggregate file metrics once per library."""
    if sort == "random":
        return query, None, (func.ferelix_shuffle(MediaItem.id, seed), MediaItem.id)
    if sort == "title_desc":
        return query, None, (letter.desc(), title.desc(), MediaItem.id)
    fallback = (letter, title, MediaItem.id)
    value = _title_metric(sort)
    if sort in ("bitrate", "bitrate_asc", "resolution", "resolution_asc", "duration", "duration_asc"):
        metrics = _file_metrics(sort, library_id, user_id)
        query = query.outerjoin(metrics, metrics.c.title_id == MediaItem.id)
        value = metrics.c.metric
    if value is None:
        return query, None, fallback
    order = value.asc() if sort.endswith("_asc") else value.desc()
    return query, value, (order.nullslast(), *fallback)


def watched_filter(user_id: int):
    # Like item_cards, a series is watched when all aired episodes are watched.
    episode = aliased(MediaItem)
    # Probe only this series. Stop at the first unwatched episode, before
    # expanding any provider JSON. A series with no aired episodes falls back
    # to its own state, unless it has a released remote gap.
    aired = (
        select(episode.id)
        .where(
            episode.series_id == MediaItem.id,
            func.likely(episode.kind == "episode"),
            or_(episode.release_date.is_(None), episode.release_date <= datetime.now(UTC).date()),
        )
        .correlate(MediaItem)
    )
    direct = select(UserItemState.item_id).where(UserItemState.user_id == user_id, UserItemState.watched.is_(True))
    gaps = released_references()
    incomplete = select(gaps.c.parent_id).where(gaps.c.kind == "season", gaps.c.series_id == MediaItem.id).exists()
    seen = MediaItem.id.in_(direct)
    return case(
        (MediaItem.kind != "series", seen),
        (aired.where(episode.id.not_in(direct)).exists(), False),
        (incomplete, False),
        (aired.exists(), True),
        else_=seen,
    )


class CatalogueFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    available_titles: bool = False
    advanced: Json[CatalogueGroup] | CatalogueGroup | None = None
    genres: list[Annotated[str, Field(min_length=1, max_length=150)]] = Field(default_factory=list, max_length=30)
    year_from: int | None = Field(default=None, ge=1, le=9999)
    year_to: int | None = Field(default=None, ge=1, le=9999)
    watched: bool | None = None
    preset: Literal["duplicates", "unmatched"] | None = None
    technology: str | None = Field(default=None, min_length=1, max_length=64)
    director: str | None = Field(default=None, min_length=1, max_length=250)
    actor: str | None = Field(default=None, min_length=1, max_length=250)
    min_score: int | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def check_range(self):
        if self.year_from and self.year_to and self.year_from > self.year_to:
            raise ValueError("Invalid year range")
        return self

    def conditions(self, user_id: int, library_id: int | None):
        if self.available_titles:
            from app.services.item_catalogue import playable_title_filter

            yield MediaItem.kind.in_(("movie", "series"))
            yield playable_title_filter(library_id)
        if self.advanced:
            yield self.advanced.predicate(user_id, library_id)
        if self.preset == "duplicates":
            yield duplicate_titles(library_id)
        elif self.preset == "unmatched":
            yield MediaItem.metadata_status == "needs_identification"
        for role, name in (("actor", self.actor), ("director", self.director)):
            if name:
                yield (
                    select(1)
                    .select_from(credit_rows)
                    .where(credit_role(role), credit_name == name)
                    .correlate(MediaItem)
                    .exists()
                )
        if self.technology:
            tags = track_technologies(library_id)
            yield MediaItem.id.in_(select(tags.c.title_id).where(tags.c.name == self.technology))
        if self.genres:
            yield select(1).select_from(genre_rows).where(genre_name.in_(self.genres)).correlate(MediaItem).exists()
        if self.year_from:
            yield release_year >= self.year_from
        if self.year_to:
            yield release_year <= self.year_to
        if self.watched is not None:
            yield watched_filter(user_id) == self.watched
        if self.min_score is not None:
            yield func.round(tmdb_score() * 10) >= self.min_score


class CatalogueRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    catalogue: CatalogueFilters
    sort: LibrarySort = "title"
    limit: int = Field(default=24, ge=1, le=100)


def tmdb_score() -> ColumnElement[float | None]:
    """Only show a score from the current TMDB association."""
    score = MediaItem.provider_data["tmdb_score"]
    return case((
        score["tmdb"].as_string() == MediaItem.provider_ids["tmdb"].as_string(),
        score["value"].as_float(),
    )).label("tmdb_score")
