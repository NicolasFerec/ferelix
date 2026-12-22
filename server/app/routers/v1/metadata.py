"""Administrator-only metadata maintenance. Provider credentials never reach the browser."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import require_admin
from app.models import Library, MediaItem, MetadataJob
from app.models.metadata import CollectionMember, CollectionRef, MetadataItemSchema, MetadataJobSchema, MetadataPatch
from app.services import activity
from app.services.collections import memberships, set_memberships
from app.services.metadata import (
    MetadataConflict,
    ProviderUnavailable,
    apply_metadata_patch,
    enqueue_metadata,
    identify_metadata,
    metadata_directory,
    queue_nfo_export,
    refresh_metadata,
    restore_metadata_fields,
    save_manual_artwork,
    search_metadata,
)
from app.services.metadata.association import preview_match, search_hint
from app.services.metadata.credentials import tmdb_token
from app.services.metadata.editor import detach_metadata, set_manual_artwork
from app.services.metadata.editor_options import (
    ArtworkOption,
    SuggestionField,
    artwork_options,
    collection_suggestions,
    prepare_artwork,
    suggestions,
)
from app.services.metadata.managers import Connection, Credentials, Manager, configuration, configure
from app.services.metadata.queue import enqueue_library_refresh
from app.services.metadata.types import MatchCandidate

router = APIRouter(prefix="/api/v1/dashboard/metadata", tags=["metadata"], dependencies=[Depends(require_admin)])
Session = Annotated[AsyncSession, Depends(get_session)]


class RevisionRequest(BaseModel):
    expected_revision: int = Field(ge=0)


class IdentifyRequest(RevisionRequest):
    provider: Literal["tmdb"]
    provider_id: str = Field(min_length=1, max_length=100)


class RefreshRequest(RevisionRequest):
    mode: Literal["missing", "unlocked"] = "unlocked"


class RestoreRequest(RevisionRequest):
    fields: list[str] = Field(min_length=1, max_length=100)


class ProviderStatus(BaseModel):
    tmdb_configured: bool
    metadata_dir: str


async def admin_item(session: AsyncSession, item_id: int) -> MediaItem:
    item = await session.get(MediaItem, item_id)
    if item is None:
        raise HTTPException(404, "Metadata item not found")
    return item


def metadata_error(error: Exception) -> HTTPException:
    if isinstance(error, MetadataConflict):
        return HTTPException(409, str(error))
    if isinstance(error, ProviderUnavailable):
        return HTTPException(503, str(error))
    return HTTPException(422, str(error))


@router.get("/managers")
def get_managers() -> dict[str, Connection]:
    result = {}
    for name in ("sonarr", "radarr"):
        if config := configuration(name):
            result[name] = Connection(**config.model_dump(exclude={"api_key"}))
    return result


@router.put("/managers/{manager}")
def set_manager(manager: Manager, payload: Credentials) -> Connection:
    try:
        configure(manager, payload)
    except ValueError as exc:
        raise HTTPException(422, "Invalid manager address, roots or key") from exc
    return Connection(**payload.model_dump(exclude={"api_key"}))


@router.delete("/managers/{manager}", status_code=204)
def remove_manager(manager: Manager) -> None:
    configure(manager, None)


class SeasonMapping(BaseModel):
    local: int = Field(ge=0, le=999)
    tmdb: str = Field(pattern=r"^[1-9][0-9]{0,11}$")
    season: int = Field(ge=0, le=999)


class SeasonMappings(RevisionRequest):
    mappings: list[SeasonMapping] = Field(max_length=20)


@router.put("/items/{item_id}/season-mappings", response_model=MetadataJobSchema)
async def set_season_mappings(item_id: int, payload: SeasonMappings, session: Session) -> MetadataJob:
    item = await admin_item(session, item_id)
    if item.kind != "series" or item.locked or (item.provider_data or {}).get("detached"):
        raise HTTPException(422, "Expected an editable series")
    positions = {m.local for m in payload.mappings}
    sources = {(m.tmdb, m.season) for m in payload.mappings}
    local = set(
        await session.scalars(
            select(MediaItem.season_number).where(MediaItem.parent_id == item.id, MediaItem.kind == "season")
        )
    )
    if not positions <= local or len(positions) != len(payload.mappings) or len(sources) != len(positions):
        raise HTTPException(422, "Unknown or repeated season")
    try:
        item = await apply_metadata_patch(session, item_id, payload.expected_revision, {})
        item.provider_data = {**item.provider_data, "season_mappings": [m.model_dump() for m in payload.mappings]}
        job = await enqueue_metadata(session, item, manual=True)
        job.recursive = True
        await session.commit()
        activity.manual_queued(job.item_id, job.id)
        await session.refresh(job)
        return job
    except ValueError as error:
        raise metadata_error(error) from error


@router.get("/providers", response_model=ProviderStatus)
async def providers() -> ProviderStatus:
    return ProviderStatus(
        tmdb_configured=bool(tmdb_token()),
        metadata_dir=str(metadata_directory()),
    )


@router.get("/search", response_model=list[MatchCandidate])
async def search(
    q: Annotated[str, Query(min_length=1, max_length=200)],
    year: Annotated[int | None, Query(ge=1800, le=2200)] = None,
    kind: Literal["movie", "series", "collection"] = "movie",
    locale: str = "fr-FR",
    provider: Literal["tmdb"] = "tmdb",
) -> list[MatchCandidate]:
    try:
        return await search_metadata(q, kind, locale, provider, year)
    except (ValueError, ProviderUnavailable) as error:
        raise metadata_error(error) from error


@router.get("/preview")
async def preview(
    kind: Literal["movie", "series", "collection"],
    provider: Literal["tmdb", "imdb"],
    provider_id: Annotated[str, Query(min_length=1, max_length=100)],
    locale: Annotated[str, Query(max_length=32)] = "fr-FR",
) -> MatchCandidate:
    try:
        return await preview_match(provider, provider_id, kind, locale)
    except (ValueError, ProviderUnavailable) as error:
        raise metadata_error(error) from error


@router.get("/jobs", response_model=list[MetadataJobSchema])
async def jobs(
    session: Session,
    status: str | None = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[MetadataJob]:
    query = select(MetadataJob)
    if status:
        query = query.where(MetadataJob.status == status)
    return list(
        await session.scalars(
            query.order_by(MetadataJob.updated_at.desc(), MetadataJob.id.desc()).offset(skip).limit(limit)
        )
    )


@router.get("/items/{item_id}", response_model=MetadataItemSchema)
async def get_metadata(item_id: int, session: Session) -> MetadataItemSchema:
    item = await admin_item(session, item_id)
    result = MetadataItemSchema.model_validate(item)
    result.collections = await memberships(session, item)
    if item.metadata_library_id:
        library = await session.get(Library, item.metadata_library_id)
        if library and item.kind in {"movie", "series"}:
            result.search_title, result.search_year = await search_hint(session, item, library)
    return result


@router.get("/collection-suggestions")
async def suggest_collections(session: Session, q: Annotated[str, Query(max_length=100)]) -> list[CollectionRef]:
    return await collection_suggestions(session, q.strip())


@router.get("/suggestions")
async def suggest_metadata(
    session: Session, field: SuggestionField, q: Annotated[str, Query(max_length=100)]
) -> list[str]:
    return await suggestions(session, field, q.strip())


@router.get("/items/{item_id}/artwork-options")
async def get_artwork_options(item_id: int, session: Session) -> list[ArtworkOption]:
    try:
        return await artwork_options(session, await admin_item(session, item_id))
    except (ValueError, ProviderUnavailable) as error:
        raise metadata_error(error) from error


@router.post("/items/{item_id}/edit", response_model=MetadataItemSchema)
async def edit_with_files(
    item_id: int,
    session: Session,
    payload: Annotated[str, Form()],
    poster: UploadFile | None = None,
    backdrop: UploadFile | None = None,
) -> MetadataItemSchema:
    try:
        patch = MetadataPatch.model_validate_json(payload)
    except ValueError as error:
        raise HTTPException(422, "Invalid metadata patch") from error
    files = {}
    for role, upload in (("poster", poster), ("backdrop", backdrop)):
        if upload:
            files[role] = await upload.read(12_000_001)
            if len(files[role]) > 12_000_000:
                raise HTTPException(413, "Artwork exceeds 12 MB")
    return await _edit(item_id, patch, session, files)


@router.patch("/items/{item_id}", response_model=MetadataItemSchema)
async def edit_metadata(item_id: int, payload: MetadataPatch, session: Session) -> MetadataItemSchema:
    return await _edit(item_id, payload, session, {})


async def _edit(
    item_id: int, payload: MetadataPatch, session: AsyncSession, files: dict[str, bytes]
) -> MetadataItemSchema:
    current = await admin_item(session, item_id)
    if current.revision != payload.expected_revision:
        raise HTTPException(409, "Metadata changed; reload before saving")
    if payload.artwork and {"provider_ids", "season_number", "episode_number"} & payload.changes.keys():
        raise HTTPException(422, "Save the association before selecting artwork")
    if "provider_ids" in payload.changes:
        raise HTTPException(422, "Use association to change provider identifiers")
    if "metadata_locale" in payload.changes:
        raise HTTPException(422, "Configure the metadata language on the library")
    try:
        prepared = await prepare_artwork(session, current, payload.artwork, files)
        locks = current.locked_fields if payload.locked_fields is None else payload.locked_fields
        if payload.collections is not None:
            locks = [*locks, "collections"]
        if "provider_ids" in current.locked_fields or current.locked:
            locks = [*locks, "provider_ids"]
        elif "provider_ids" in locks:
            raise ValueError("Use association to lock provider identifiers")
        item = await apply_metadata_patch(
            session,
            item_id,
            payload.expected_revision,
            payload.changes,
            locks=[*locks, *prepared],
            locked=payload.locked,
        )
        if payload.collections is not None:
            await set_memberships(session, item, payload.collections)
        for role, (location, digest) in prepared.items():
            await set_manual_artwork(session, item, role, location, digest)
        await queue_nfo_export(session, item)
        result = await get_metadata(item_id, session)
        await session.commit()
        activity.manual_cancelled(item_id)
        activity.catalogue_changed(manual=True)
        return result
    except (ValueError, ProviderUnavailable) as error:
        await session.rollback()
        raise metadata_error(error) from error


@router.post("/items/{item_id}/detach", response_model=MetadataItemSchema)
async def detach(item_id: int, payload: RevisionRequest, session: Session) -> MetadataItemSchema:
    await admin_item(session, item_id)
    try:
        await detach_metadata(session, item_id, payload.expected_revision)
        await session.commit()
        activity.manual_cancelled(item_id)
        activity.catalogue_changed(manual=True)
        return await get_metadata(item_id, session)
    except ValueError as error:
        await session.rollback()
        raise metadata_error(error) from error


@router.post("/items/{item_id}/identify", response_model=MetadataJobSchema)
async def identify(item_id: int, payload: IdentifyRequest, session: Session) -> MetadataJob:
    await admin_item(session, item_id)
    try:
        job = await identify_metadata(
            session, item_id, payload.expected_revision, payload.provider, payload.provider_id
        )
        await session.commit()
        activity.manual_queued(job.item_id, job.id)
        await session.refresh(job)
        return job
    except (ValueError, ProviderUnavailable) as error:
        raise metadata_error(error) from error


class SelectionRefreshRequest(BaseModel):
    item_ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=100)


class SelectionRefreshResponse(BaseModel):
    skipped: list[int]


def _can_refresh(item: MediaItem) -> bool:
    if (item.provider_data or {}).get("detached"):
        return False
    if item.kind in {"season", "episode"} and item.series_id is None:
        return False
    if item.kind == "season" and item.season_number is None:
        return False
    if item.kind == "episode":
        return item.episode_number is not None
    return item.kind != "collection" or bool(item.provider_ids.get("tmdb"))


async def _queue_selection(
    session: AsyncSession, roots: list[MediaItem], *, collection_id: int | None = None, mode: str = "unlocked"
) -> tuple[list[tuple[int, int]], list[int]]:
    targets = {item.id: item for item in roots if _can_refresh(item)}
    skipped = [item.id for item in roots if item.id not in targets]
    collections = {item.id for item in targets.values() if item.kind == "collection"}
    if collection_id is not None:
        collections.add(collection_id)
    if collections:
        # The provider job already processes the saga's own films. Manual links can span libraries.
        members = await session.scalars(
            select(MediaItem).where(
                MediaItem.id.in_(
                    select(CollectionMember.item_id).where(CollectionMember.collection_id.in_(collections))
                )
            )
        )
        for member in members:
            if member.kind != "collection" and _can_refresh(member):
                targets[member.id] = member
    series = {item.id for item in targets.values() if item.kind == "series"}
    seasons = {item.id for item in targets.values() if item.kind == "season"}
    jobs = []
    for item in targets.values():
        if item.kind in {"season", "episode"} and item.series_id in series:
            continue
        if item.kind == "episode" and item.parent_id in seasons:
            continue
        job = await refresh_metadata(session, item.id, item.revision, mode)
        jobs.append((job.item_id, job.id))
    return jobs, skipped


@router.post("/selection/refresh")
async def refresh_selection(payload: SelectionRefreshRequest, session: Session) -> SelectionRefreshResponse:
    """Queue manual refreshes in one transaction. Skip descendants covered by a selected series or season."""
    ids = set(payload.item_ids)
    roots = list(await session.scalars(select(MediaItem).where(MediaItem.id.in_(ids)).order_by(MediaItem.id)))
    if len(roots) != len(ids):
        raise HTTPException(404, "Metadata item not found")
    try:
        jobs, skipped = await _queue_selection(session, roots)
        await session.commit()
    except (ValueError, ProviderUnavailable) as error:
        await session.rollback()
        raise metadata_error(error) from error
    for item_id, job_id in jobs:
        activity.manual_queued(item_id, job_id)
    return SelectionRefreshResponse(skipped=skipped)


@router.post("/items/{item_id}/refresh", response_model=MetadataJobSchema)
async def refresh(item_id: int, payload: RefreshRequest, session: Session) -> MetadataJob:
    item = await admin_item(session, item_id)
    try:
        job = await refresh_metadata(session, item_id, payload.expected_revision, payload.mode)
        jobs = [(job.item_id, job.id)]
        if item.kind == "collection":
            extra, _ = await _queue_selection(session, [], collection_id=item_id, mode=payload.mode)
            jobs.extend(extra)
        await session.commit()
        for target_id, job_id in jobs:
            activity.manual_queued(target_id, job_id)
        await session.refresh(job)
        return job
    except (ValueError, ProviderUnavailable) as error:
        raise metadata_error(error) from error


@router.post("/items/{item_id}/restore", response_model=MetadataItemSchema)
async def restore(item_id: int, payload: RestoreRequest, session: Session) -> MediaItem:
    await admin_item(session, item_id)
    try:
        item = await restore_metadata_fields(session, item_id, payload.expected_revision, payload.fields)
        await queue_nfo_export(session, item)
        await session.commit()
        activity.manual_cancelled(item_id)
        activity.catalogue_changed(manual=True)
        return item
    except (ValueError, ProviderUnavailable) as error:
        raise metadata_error(error) from error


@router.post("/items/{item_id}/images/{role}", response_model=MetadataItemSchema)
async def upload_image(
    item_id: int,
    role: Literal["poster", "backdrop"],
    session: Session,
    expected_revision: Annotated[int, Form(ge=0)],
    file: Annotated[UploadFile, File()],
) -> MediaItem:
    await admin_item(session, item_id)
    payload = await file.read(12_000_001)
    if len(payload) > 12_000_000:
        raise HTTPException(413, "Artwork exceeds 12 MB")
    try:
        await save_manual_artwork(session, item_id, expected_revision, role, payload)
        await queue_nfo_export(session, await admin_item(session, item_id))
        await session.commit()
        activity.manual_cancelled(item_id)
        activity.catalogue_changed(manual=True)
        return await admin_item(session, item_id)
    except (ValueError, ProviderUnavailable) as error:
        raise metadata_error(error) from error


@router.post("/libraries/{library_id}/refresh")
async def refresh_library(library_id: int, session: Session) -> int:
    library = await session.get(Library, library_id)
    if library is None or not library.enabled:
        raise HTTPException(404, "Active library not found")
    count = await enqueue_library_refresh(session, library_id)
    await session.commit()
    return count
