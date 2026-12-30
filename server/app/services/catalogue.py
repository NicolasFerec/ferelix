"""Bounded catalogue queries, independent from playback detail loading."""

import os
import secrets
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import ColumnElement, Select, and_, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only, raiseload

from app.models import (
    Library,
    MediaCardSchema,
    MediaFile,
    MediaItem,
    MediaItemFile,
    MediaView,
    MediaViewSchema,
    RecommendationRow,
    WatchlistEntry,
)
from app.models.metadata import ItemCardSchema
from app.services import shelf_cache
from app.services.catalogue_filters import CatalogueFilters, CatalogueRow, catalogue_order
from app.services.catalogue_rules import CatalogueGroup, CatalogueRule
from app.services.library_paths import library_roots
from app.services.recommendation_row import apply_filter_criteria, recommendation_ordering


def watchlist_membership(user_id: int) -> ColumnElement[bool]:
    return (
        select(WatchlistEntry.id)
        .where(WatchlistEntry.user_id == user_id, WatchlistEntry.media_file_id == MediaFile.id)
        .exists()
    )


def available_file_filter(library_id: int | None = None) -> ColumnElement[bool]:
    """Match an enabled library by a literal directory prefix, never a LIKE pattern."""
    roots = library_roots()
    prefix = func.rtrim(roots.c.path, os.sep).concat(os.sep)
    library = select(roots.c.id).where(
        roots.c.enabled.is_(True),
        func.substr(MediaFile.file_path, 1, func.length(prefix)) == prefix,
    )
    if library_id is not None:
        library = library.where(roots.c.id == library_id)
    return and_(MediaFile.deleted_at.is_(None), library.exists())


def visible_media_filter(library_id: int | None = None) -> ColumnElement[bool]:
    return and_(MediaFile.trailer_for.is_(None), available_file_filter(library_id))


def media_card_query(user_id: int) -> Select[MediaFile, MediaView, bool]:
    return (
        select(MediaFile, MediaView, watchlist_membership(user_id))
        .where(MediaFile.trailer_for.is_(None))
        .outerjoin(MediaView, and_(MediaView.media_file_id == MediaFile.id, MediaView.user_id == user_id))
        .options(
            load_only(
                MediaFile.id,
                MediaFile.file_name,
                MediaFile.file_extension,
                MediaFile.duration,
                MediaFile.width,
                MediaFile.height,
                MediaFile.codec,
                MediaFile.bitrate,
                MediaFile.created_at,
                raiseload=True,
            ),
            raiseload("*"),
        )
    )


def media_card(media_file: MediaFile, view: MediaView | None, in_watchlist: bool = False) -> MediaCardSchema:
    card = MediaCardSchema.model_validate(media_file)
    card.user_view = MediaViewSchema.model_validate(view) if view else None
    card.in_watchlist = in_watchlist
    return card


def legacy_titles(row: RecommendationRow, library: Library):
    """Project legacy file ranks onto unique library titles, without the preview limit."""
    from app.services.item_catalogue import visible_item_filter

    criteria = dict(row.filter_criteria)
    criteria.pop("limit", None)
    offset = criteria.pop("offset", 0)
    movie = library.library_type == "movie"
    ranked = (
        apply_filter_criteria(
            select(MediaFile.id, func.row_number().over(order_by=recommendation_ordering(criteria)).label("position")),
            criteria,
            library.paths,
        )
        .order_by(None)
        .subquery()
    )
    title_id = MediaItem.id if movie else MediaItem.series_id
    titles = (
        select(title_id.label("id"), func.min(ranked.c.position).label("position"))
        .select_from(ranked)
        .join(MediaItemFile, MediaItemFile.media_file_id == ranked.c.id)
        .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
        .where(MediaItem.kind == ("movie" if movie else "episode"), title_id.is_not(None))
        .group_by(title_id)
        .subquery()
    )
    return (
        select(titles)
        .join(MediaItem, MediaItem.id == titles.c.id)
        .where(visible_item_filter(library.id))
        .order_by(titles.c.position, titles.c.id)
        .offset(offset)
    )


def browse_spec(row: RecommendationRow) -> CatalogueRow | None:
    if "catalogue" in row.filter_criteria:
        spec = CatalogueRow.model_validate(row.filter_criteria)
        spec.catalogue.available_titles = True
        if row.is_special and spec.sort == "release":
            # Resolve today when browsing so the shelf and expanded grid share the same cutoff.
            today = datetime.now(UTC).date().isoformat()
            spec.catalogue.advanced = CatalogueGroup(
                mode="and", rules=[CatalogueRule(field="release_date", op="lte", value=today)]
            )
        return spec
    if row.is_special:
        # Existing Recently Added rows predate the title catalogue.
        return CatalogueRow(
            catalogue=CatalogueFilters(available_titles=True),
            sort="added",
            limit=min(row.filter_criteria.get("limit", 20), 100),
        )
    return None


def row_seeds(rows: Sequence[tuple[RecommendationRow, Library]], user_id: int, seed: int | None) -> dict[int, int]:
    """Derive a distinct order per row for the lifetime of a page visit."""
    if seed is None:
        seed = secrets.randbits(32)
    return {
        row.id: hash((seed, user_id, row.id)) & 0xFFFFFFFF
        for row, _ in rows
        if row.filter_criteria.get("sort") == "random"
    }


async def _title_rows(
    session: AsyncSession, user_id: int, rows: Sequence[tuple[RecommendationRow, Library]], seeds: dict[int, int]
) -> dict[int, list[ItemCardSchema]]:
    """Batch dynamic title rows with the same ordering as the library."""
    from app.services.item_catalogue import item_cards, visible_item_filter

    selections = []
    ranked: dict[int, list[int]] = {}
    misses = {}
    generation = shelf_cache.revision(session.sync_session)
    for row, library in rows:
        spec = browse_spec(row)
        if spec is None:
            continue
        ranked[row.id] = []
        # Explicit allowlist. Custom rules can compare personal ratings or
        # watched status. Duration depends on the viewer's selected edition.
        if (
            generation is not None
            and spec.sort
            in ("added", "added_asc", "release", "release_asc", "title", "title_desc", "score", "score_asc")
            and spec.catalogue.watched is None
            and (not spec.catalogue.advanced or (row.is_special and spec.sort == "release"))
        ):
            key = (session.get_bind(), library.id, library.library_type, row.id, spec.model_dump_json())
            cached = shelf_cache.shelves.get(key)
            if cached is not None:
                ranked[row.id] = list(cached)
                continue
            misses[row.id] = key
        query, _, order = catalogue_order(select(MediaItem.id), spec.sort, library.id, user_id, seeds.get(row.id, 0))
        kind = "movie" if library.library_type == "movie" else "series"
        page = (
            query
            .add_columns(func.row_number().over(order_by=order).label("position"))
            .where(
                visible_item_filter(library.id),
                MediaItem.kind == kind,
                *spec.catalogue.conditions(user_id, library.id),
            )
            .order_by(*order)
            .limit(spec.limit)
            .subquery()
        )
        selections.append(select(literal(row.id).label("row_id"), page.c.id, page.c.position))
    if selections:
        candidates = union_all(*selections).subquery()
        pairs = await session.execute(
            select(candidates).order_by(candidates.c.row_id, candidates.c.position, candidates.c.id)
        )
        for pair in pairs:
            ranked[pair.row_id].append(pair.id)
        for row_id, key in misses.items():
            shelf_cache.shelves.put(key, tuple(ranked[row_id]), generation)
    ids = list(dict.fromkeys(item for group in ranked.values() for item in group))
    cards = {card.id: card for card in await item_cards(session, user_id, ids)}
    return {row_id: [cards[item] for item in group if item in cards] for row_id, group in ranked.items()}


async def recommendation_cards(
    session: AsyncSession, user_id: int, rows: Sequence[tuple[RecommendationRow, Library]], seeds: dict[int, int]
) -> dict[int, Sequence[MediaCardSchema | ItemCardSchema]]:
    result: dict[int, Sequence[MediaCardSchema | ItemCardSchema]] = {}
    result.update(await _title_rows(session, user_id, rows, seeds))
    result.update(await _file_cards(session, user_id, [(row, lib) for row, lib in rows if row.id not in result]))
    return result


async def _file_cards(
    session: AsyncSession, user_id: int, rows: Sequence[tuple[RecommendationRow, Library]]
) -> dict[int, list[MediaCardSchema]]:
    """Fetch all row cards and current-user progress in one bounded SQL request."""
    if not rows:
        return {}
    selections = []
    for row, library in rows:
        criteria = {**row.filter_criteria, "limit": min(row.filter_criteria.get("limit", 24), 100)}
        ranked = apply_filter_criteria(
            select(MediaFile.id, func.row_number().over(order_by=recommendation_ordering(criteria)).label("position")),
            criteria,
            library.paths,
        ).subquery()
        selections.append(select(literal(row.id).label("row_id"), ranked.c.id, ranked.c.position))
    candidates = union_all(*selections).subquery()
    result = await session.execute(
        media_card_query(user_id)
        .join(candidates, candidates.c.id == MediaFile.id)
        .add_columns(candidates.c.row_id)
        .order_by(candidates.c.row_id, candidates.c.position)
    )
    cards: dict[int, list[MediaCardSchema]] = {row.id: [] for row, _library in rows}
    for media_file, view, in_watchlist, row_id in result:
        cards[row_id].append(media_card(media_file, view, in_watchlist))
    from app.services.item_catalogue import enrich_file_cards

    await enrich_file_cards(session, user_id, [card for group in cards.values() for card in group])
    return cards
