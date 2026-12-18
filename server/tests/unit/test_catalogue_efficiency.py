"""Integration boundaries for catalogue work, cache freshness and safe retention."""

import asyncio
import json
import os
from collections import Counter
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from sqlalchemy import event, func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import Artwork, Base, Library, MediaFile, MediaItem, MediaItemFile, MetadataCache, MetadataJob
from app.models.metadata import EpisodeArtworkJob, ManagedImage
from app.services import item_discovery, library_storage, metadata_jobs, poster_cards
from app.services.metadata import engine, enrichment, http, queue
from app.services.metadata.http import utcnow
from app.services.metadata.merge import _save_children
from app.services.metadata.providers import TMDB, tmdb_proposal
from app.services.metadata.types import MetadataProposal


@pytest.fixture
async def catalogue_session(tmp_path):
    # Concurrent workers use separate connections, as in the Docker deployment.
    database = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/catalogue.db")
    try:
        async with database.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(database, expire_on_commit=False)() as session:
            yield session
    finally:
        await database.dispose()


@pytest.mark.parametrize("kind", ["movie", "tv_show"])
async def test_batch_discovery(catalogue_session, kind, tmp_path):
    factory = async_sessionmaker(catalogue_session.bind, expire_on_commit=False)
    catalogue_session.add(Library(name="library", library_type=kind, path=str(tmp_path)))
    for i in range(100):
        name = f"Show {i // 20:03d}/Show.S01E{i % 20 + 1:02d}.mkv" if kind == "tv_show" else f"Movie {i:03d}.mkv"
        catalogue_session.add(
            MediaFile(file_path=str(tmp_path / name), file_name=name, file_extension=".mkv", file_size=10)
        )
    await catalogue_session.commit()
    counts = Counter()

    def record(conn, cur, sql, *_):
        counts[sql.split()[0]] += 1

    bind = catalogue_session.bind.sync_engine
    event.listen(bind, "before_cursor_execute", record)
    try:
        assert await item_discovery.discover_items(session_factory=factory) == 100
    finally:
        event.remove(bind, "before_cursor_execute", record)
    assert 0 < counts["SELECT"] <= 25
    assert await catalogue_session.scalar(select(func.count()).select_from(MediaItemFile)) == 100
    assert await catalogue_session.scalar(select(func.count()).select_from(MetadataJob)) == (
        5 if kind == "tv_show" else 100
    )
    assert await item_discovery.discover_items(session_factory=factory) == 0


async def test_four_network_slots_isolate_related_items(catalogue_session, monkeypatch):
    factory = async_sessionmaker(catalogue_session.bind, expire_on_commit=False)
    show = MediaItem(kind="series", title="Show")
    await queue_new(catalogue_session, show)
    episode = MediaItem(kind="episode", title="Child", series_id=show.id)
    await queue_new(catalogue_session, episode)
    for i in range(4):
        await queue_new(catalogue_session, MediaItem(kind="movie", title=str(i)))
    await catalogue_session.commit()
    running = set()
    release = asyncio.Event()
    ready = asyncio.Event()

    async def fetch(claim, client, factory):
        running.add(claim.item.title)
        if len(running) == 4:
            ready.set()
        await release.wait()
        return MetadataProposal(claim.item.kind, {"title": claim.item.title})

    monkeypatch.setattr(engine, "_fetch_claimed", fetch)
    tasks = [asyncio.create_task(engine.process_metadata_jobs(session_factory=factory)) for _ in range(5)]
    try:
        await asyncio.wait_for(ready.wait(), 3)
        assert running == {"Show", "0", "1", "2"}
    finally:
        release.set()
        results = await asyncio.gather(*tasks)
    assert sum(results) == 4
    assert not engine._active


async def queue_new(session, item):
    session.add(item)
    await queue.enqueue_metadata(session, item)


async def test_unchanged_hierarchy_does_not_rewrite_or_requeue_stills(catalogue_session, tmp_path, monkeypatch):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    root = MediaItem(kind="series", title="Series")
    catalogue_session.add(root)
    await catalogue_session.flush()
    episode = MetadataProposal(
        "episode", {"title": "Test", "season_number": 1, "episode_number": 1}, deferred_still="still"
    )
    proposal = MetadataProposal(
        "series", children=[MetadataProposal("season", {"title": "One", "season_number": 1}, children=[episode])]
    )
    season = MediaItem(kind="season", parent_id=root.id, series_id=root.id, season_number=1)
    catalogue_session.add(season)
    await catalogue_session.flush()
    catalogue_session.add(
        MediaItem(kind="episode", parent_id=season.id, series_id=root.id, season_number=1, episode_number=1)
    )
    await catalogue_session.flush()
    await _save_children(catalogue_session, root, proposal, root.id)
    await catalogue_session.commit()
    child = await catalogue_session.scalar(select(MediaItem).where(MediaItem.kind == "episode"))
    revision = child.revision
    job = await catalogue_session.get(EpisodeArtworkJob, child.id)
    assert job.source == "still"
    await catalogue_session.delete(job)
    path = tmp_path / "artwork/episode.webp"
    path.parent.mkdir()
    path.touch()
    catalogue_session.add(
        Artwork(item_id=child.id, role="backdrop", source="still", path="artwork/episode.webp", sha256="hash")
    )
    await catalogue_session.commit()
    await _save_children(catalogue_session, root, proposal, root.id)
    await catalogue_session.refresh(child)
    assert child.revision == revision and await catalogue_session.get(EpisodeArtworkJob, child.id) is None
    episode.provenance = {"title": {"source": "local"}}
    await _save_children(catalogue_session, root, proposal, root.id)
    assert child.revision == revision + 1
    path.unlink()
    await _save_children(catalogue_session, root, proposal, root.id)
    assert (await catalogue_session.get(EpisodeArtworkJob, child.id)).source == "still"


async def test_archive_cache_and_manual_refresh(catalogue_session, monkeypatch):
    factory = async_sessionmaker(catalogue_session.bind, expire_on_commit=False)
    calls = Counter()
    summary = {"season_number": 1, "episode_count": 20}

    async def get(fetch, url, *args):
        await asyncio.sleep(0)
        key = url.split("?")[0].split("/")[-1]
        calls[key] += 1
        data = (
            {"id": 45, "name": "Show", "seasons": [summary, {"season_number": 2, "air_date": "2020-01-01"}]}
            if key == "45"
            else {"id": int(key), "episodes": []}
        )
        return json.dumps(data).encode()

    monkeypatch.setattr(http, "paced_download", get)
    tmdb = TMDB(http.CachedHTTP(factory), "test")
    await tmdb.fetch("45", "series", "fr-FR")
    now = utcnow()
    monkeypatch.setattr(http, "utcnow", lambda: now + timedelta(days=2))
    await tmdb.fetch("45", "series", "fr-FR")
    assert calls == {"45": 2, "1": 1, "2": 2}
    summary["episode_count"] = 21
    monkeypatch.setattr(http, "utcnow", lambda: now + timedelta(days=4))
    await tmdb.fetch("45", "series", "fr-FR")
    assert calls["1"] == 2
    await TMDB(http.CachedHTTP(factory, fresh=True), "test").fetch("45", "series", "fr-FR")
    assert calls == {"45": 4, "1": 3, "2": 4}


async def test_library_policy(catalogue_session, monkeypatch):
    factory = async_sessionmaker(catalogue_session.bind, expire_on_commit=False)
    monkeypatch.setattr(metadata_jobs, "async_session_maker", factory)
    for days in [-1, 0, 1, 7, 30, 90]:
        lib = Library(name=str(days), path=f"/{days}", metadata_refresh_days=days)
        catalogue_session.add(lib)
        await catalogue_session.flush()
        catalogue_session.add(
            MediaItem(
                title=str(days), kind="movie", metadata_library_id=lib.id, updated_at=utcnow() - timedelta(days=10)
            )
        )
    await catalogue_session.commit()
    assert await metadata_jobs.enqueue_due_metadata() == 3
    assert set(await catalogue_session.scalars(select(MediaItem.title).join(MetadataJob))) == {"0", "1", "7"}


async def test_retention_and_usage(catalogue_session, monkeypatch, tmp_path):
    monkeypatch.setenv("FERELIX_THUMBNAIL_DIR", str(tmp_path))
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    factory = async_sessionmaker(catalogue_session.bind, expire_on_commit=False)
    old = utcnow() - timedelta(days=40)
    for provider in ("anidb", "tmdb"):
        catalogue_session.add(MetadataCache(key=provider, provider=provider, payload={}, expires_at=old))
    thumb = tmp_path / ("b" * 64 + ".webp")
    unrelated = tmp_path / ("c" * 64 + ".webp")
    for path in (thumb, unrelated):
        path.write_bytes(b"webp")
        os.utime(path, (1, 1))
    file = MediaFile(
        file_name="Movie", file_path="/movie.mkv", file_size=1, file_extension=".mkv", thumbnail_path=str(thumb)
    )
    catalogue_session.add(file)
    await catalogue_session.commit()
    assert library_storage.image_usage().thumbnail_bytes == 8
    await library_storage.maintain_storage(7, factory)
    assert not await catalogue_session.get(MetadataCache, "anidb")
    assert not await catalogue_session.get(MetadataCache, "tmdb")
    file.thumbnail_path = None
    await catalogue_session.commit()
    await library_storage.maintain_storage(7, factory)
    assert thumb.is_file()
    tracked = await catalogue_session.get(ManagedImage, str(thumb))
    assert tracked.unused_since
    tracked.unused_since = old
    await catalogue_session.commit()
    await library_storage.maintain_storage(7, factory)
    assert not thumb.exists() and unrelated.exists()


async def test_series_uses_full_quality_episode_stills(test_library, monkeypatch):
    row = MediaItem(title="Show", kind="series", provider_data={}, metadata_locale="fr-FR")
    ep = tmdb_proposal({"id": 42, "still_path": "/x.jpg"}, "episode", "fr-FR")
    proposal = MetadataProposal("series", children=[MetadataProposal("season", children=[ep])])
    monkeypatch.setattr(TMDB, "fetch", AsyncMock(return_value=proposal))
    result = await enrichment._fetch_remote(row, {"tmdb": "1"}, http.CachedHTTP(), [])
    assert result.children[0].children[0].artwork["backdrop"] == "https://image.tmdb.org/t/p/w780/x.jpg"


def test_sweep_rejects_symlinks_library_files_and_reused_images(tmp_path, monkeypatch):
    from app.services.image_cache import reuse_image

    monkeypatch.setenv("FERELIX_THUMBNAIL_DIR", str(tmp_path))
    path = tmp_path / ("a" * 64 + ".webp")
    path.write_bytes(b"image")
    os.utime(path, (1, 1))
    link = tmp_path / ("b" * 64 + ".webp")
    link.symlink_to(path)
    assert not library_storage._discard(link, [], 100)
    assert not library_storage._discard(path, [tmp_path], 100)
    assert reuse_image(path)
    assert not library_storage._discard(path, [], 100)
    assert path.read_bytes() == b"image" and link.is_symlink()


async def test_storage_and_refresh_settings_are_admin_scoped(
    client, admin_auth_headers, test_library, monkeypatch, tmp_path
):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    monkeypatch.setenv("FERELIX_THUMBNAIL_DIR", str(tmp_path))
    url = "/api/v1/dashboard/image-storage"
    assert (await client.get(url)).status_code in (401, 403)
    assert (await client.get(url, headers=admin_auth_headers)).json() == {"artwork_bytes": 0, "thumbnail_bytes": 0}
    endpoint = f"/api/v1/dashboard/libraries/{test_library.id}"
    assert (
        await client.patch(endpoint, headers=admin_auth_headers, json={"metadata_refresh_days": -2})
    ).status_code == 422
    response = await client.patch(endpoint, headers=admin_auth_headers, json={"metadata_refresh_days": -1})
    assert response.status_code == 200
    assert response.json()["metadata_refresh_days"] == -1
    assert "compact_stills" not in response.json()


@pytest.mark.parametrize("first_kind", ["movie", "collection"])
async def test_collection_refresh_reserves_all_members(catalogue_session, monkeypatch, first_kind):
    session = catalogue_session
    saga = MediaItem(kind="collection", title="Saga", provider_ids={"tmdb": "1"})
    session.add(saga)
    await session.flush()
    movies = [
        MediaItem(kind="movie", title=str(n), collection_id=saga.id, provider_ids={"tmdb": str(n)}) for n in (2, 3)
    ]
    unrelated = MediaItem(kind="movie", title="Other")
    ordered = [saga, *movies] if first_kind == "collection" else [*movies, saga]
    for item in [*ordered, unrelated]:
        await queue_new(session, item)
    await session.commit()
    factory = async_sessionmaker(session.bind, expire_on_commit=False)
    started = asyncio.Event()
    release = asyncio.Event()

    async def fetch(claim, client, factory):
        if claim.item.id == ordered[0].id:
            started.set()
            await release.wait()
        return MetadataProposal(claim.item.kind, {"title": claim.item.title})

    monkeypatch.setattr(engine, "_fetch_claimed", fetch)
    task = asyncio.create_task(engine.process_metadata_jobs(session_factory=factory))
    try:
        await asyncio.wait_for(started.wait(), 3)
        assert await engine.process_metadata_jobs(session_factory=factory) == 1
        done = await session.scalar(select(MetadataJob.item_id).where(MetadataJob.status == "done"))
        assert done == unrelated.id
    finally:
        release.set()
        await task
    assert await engine.process_metadata_jobs(limit=2, session_factory=factory) == 2


@pytest.mark.parametrize("mode", ["unlocked", "missing"])
async def test_retained_still_cancels_superseded_download(catalogue_session, tmp_path, monkeypatch, mode):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    session = catalogue_session
    root = MediaItem(kind="series", title="Show")
    session.add(root)
    await session.flush()
    episode = MetadataProposal(
        "episode", {"title": "Test", "season_number": 1, "episode_number": 1}, deferred_still="B"
    )
    proposal = MetadataProposal(
        "series", children=[MetadataProposal("season", {"title": "One", "season_number": 1}, children=[episode])]
    )
    season = MediaItem(kind="season", parent_id=root.id, series_id=root.id, season_number=1)
    session.add(season)
    await session.flush()
    session.add(MediaItem(kind="episode", parent_id=season.id, series_id=root.id, season_number=1, episode_number=1))
    await session.flush()
    await _save_children(session, root, proposal, root.id)
    await session.commit()
    job = await session.scalar(select(EpisodeArtworkJob))
    path = tmp_path / "artwork/episode.webp"
    path.parent.mkdir()
    path.touch()
    session.add(Artwork(item_id=job.item_id, role="backdrop", source="A", path="artwork/episode.webp", sha256="a"))
    await session.commit()
    session.expunge(job)
    episode.deferred_still = "A" if mode == "unlocked" else "C"
    await _save_children(session, root, proposal, root.id, mode)
    await session.commit()
    assert await session.get(EpisodeArtworkJob, job.item_id) is None
    monkeypatch.setattr(engine, "_one_artwork", AsyncMock(return_value=("artwork/b.webp", "b", "B")))
    await engine._episode_image(job, async_sessionmaker(session.bind, expire_on_commit=False))
    assert await session.scalar(select(Artwork.source)) == "A"


async def test_collection_discovered_during_download_requeues_full_movie(catalogue_session, monkeypatch):
    session = catalogue_session
    movie = MediaItem(kind="movie", title="Film", provider_ids={"tmdb": "1"})
    await queue_new(session, movie)
    await session.commit()
    factory = async_sessionmaker(session.bind, expire_on_commit=False)

    async def fetch(claim, client, factory):
        # A concurrent movie import links this previously ungrouped title.
        if claim.item.collection_id is None:
            collection = MediaItem(kind="collection", title="Saga")
            session.add(collection)
            await session.flush()
            movie.collection_id = collection.id
            movie.revision += 1
            await session.commit()
        return MetadataProposal("movie", {"title": "Detailed film"})

    monkeypatch.setattr(engine, "_fetch_claimed", fetch)
    assert await engine.process_metadata_jobs(session_factory=factory) == 0
    assert await session.scalar(select(MetadataJob.status)) == "pending"
    assert await engine.process_metadata_jobs(session_factory=factory) == 1
    await session.refresh(movie)
    assert movie.title == "Detailed film"


def test_card_cache_is_counted_and_removed_with_original(tmp_path, monkeypatch):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    source = tmp_path / "artwork" / "ab" / ("ab" * 32 + ".webp")
    source.parent.mkdir(parents=True)
    source.write_bytes(b"original")
    card = source.with_suffix(".w300.webp")
    card.write_bytes(b"small")
    os.utime(source, (1, 1))
    assert library_storage.image_usage().artwork_bytes == 13
    assert not library_storage._discard(source, [source.parent], 100)
    assert card.exists()
    assert library_storage._discard(source, [], 100)
    assert not source.exists() and not card.exists()


async def test_card_cache_failure_and_symlink_fall_back_to_original(tmp_path, monkeypatch):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    relative = "artwork/ab/" + "ab" * 32 + ".webp"
    source = tmp_path / relative
    source.parent.mkdir(parents=True)
    Image.new("RGB", (400, 600)).save(source)
    card = source.with_suffix(".w300.webp")
    foreign = tmp_path / "private"
    foreign.write_bytes(b"private")
    card.symlink_to(foreign)
    assert await poster_cards.resolve_artwork(relative, True) == (source, False)
    assert foreign.read_bytes() == b"private"
    card.unlink()

    def read_only(*args):
        raise PermissionError

    monkeypatch.setattr(poster_cards, "atomic_write", read_only)
    assert await poster_cards.resolve_artwork(relative, True) == (source, False)
    assert not card.exists()
    source.unlink()
    assert await poster_cards.resolve_artwork(relative, True) is None
