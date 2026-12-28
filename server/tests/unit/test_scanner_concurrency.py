"""Scanner isolation checks using a real, independently connected SQLite database."""

import asyncio
import threading
from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import patch

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import Artwork, AudioTrack, Base, Library, MediaFile, MediaItem, MediaItemFile, Settings
from app.models.library import LibraryFolder
from app.services import activity, library_watch, probe_queue, scan_workers, scanner
from app.services.metadata import engine
from app.services.metadata.types import MetadataProposal


@pytest.fixture
async def scan_database(tmp_path: Path) -> AsyncGenerator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path}/scan.db",
        connect_args={"timeout": 0.2},
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


@pytest.mark.parametrize("existing", [False, True], ids=["new-files", "changed-files"])
async def test_slow_extraction_does_not_block_other_database_writes(
    scan_database: async_sessionmaker[AsyncSession], tmp_path: Path, existing: bool
) -> None:
    media_directory = tmp_path / "movies"
    media_directory.mkdir()
    paths = [media_directory / "a.mkv", media_directory / "b.mkv"]
    for path in paths:
        path.write_bytes(b"fake-media")
    async with scan_database() as session:
        library = Library(name="test", path=str(media_directory), enabled=True)
        session.add(library)
        if existing:
            session.add_all([
                MediaFile(file_path=str(path), file_name=path.name, file_extension=".mkv", file_size=1)
                for path in paths
            ])
        await session.commit()

    entered = threading.Event()
    release = threading.Event()
    calls = 0
    metadata = {"duration": 60, "codec": "h264"}

    def slow_operation(*_args: object, **_kwargs: object) -> dict | None:
        nonlocal calls
        calls += 1
        if calls == 2:
            entered.set()
            if not release.wait(timeout=5):
                raise TimeoutError("Test failed to release extraction")
        return metadata

    async def scan() -> dict[str, int | bool]:
        async with scan_database() as session:
            return await scanner.scan_library_path(session, library)

    with patch("app.services.scanner.extract_video_metadata", side_effect=slow_operation):
        task = asyncio.create_task(scan())
        try:
            assert await asyncio.to_thread(entered.wait, 5), "The second extraction never started"
            # Progress reports/heartbeats require this same SQLite writer lock.
            # The write must complete before the blocked extraction is released.
            async with scan_database() as session:
                session.add(Library(name="parallel-write", path="/other", enabled=True))
                await session.commit()
        finally:
            release.set()
            result = await asyncio.wait_for(task, timeout=5)
        assert result["updated" if existing else "new"] == 2


async def test_overlapping_scan_jobs_coalesce_and_release_the_slot(
    scan_database: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    async with scan_database() as session:
        library = Library(name="test", path="/movies", enabled=True)
        session.add(library)
        await session.commit()
    monkeypatch.setattr(scanner, "async_session_maker", scan_database)
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def scan(*_args: object) -> dict[str, int | bool]:
        nonlocal calls
        calls += 1
        entered.set()
        await release.wait()
        return {"new": 1}

    monkeypatch.setattr(scanner, "scan_library_path", scan)
    task = asyncio.create_task(scanner.scan_library_job(library.id, job_id="first"))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        assert scanner.schedule_library_scan(AsyncIOScheduler(), library.id) == "first"
        assert await scanner.scan_library_job(library.id, job_id="second") == {"skipped": True}
        assert calls == 1
    finally:
        release.set()
        await task
    assert await scanner.scan_library_job(library.id, job_id="third") == {"new": 1}
    assert calls == 2


def test_pending_scan_requests_reuse_the_scheduled_job() -> None:
    scheduler = AsyncIOScheduler()
    first = scanner.schedule_library_scan(scheduler, 123, "test")
    assert scanner.schedule_library_scan(scheduler, 123, "test") == first
    assert len(scheduler.get_jobs()) == 1


async def test_live_library_changes(scan_database, tmp_path, monkeypatch):
    root = tmp_path / "movies"
    root.mkdir()
    sibling = root / "untouched.mkv"
    sibling.write_bytes(b"untouched")
    async with scan_database() as session:
        library = Library(name="Movies", path=str(root))
        session.add(library)
        await session.commit()
    monkeypatch.setattr(library_watch, "async_session_maker", scan_database)
    monkeypatch.setattr(library_watch, "_SETTLE_SECONDS", 0.3)
    probes = []

    def extract(path):
        probes.append(path)
        return {"duration": 120, "codec": "h264"}

    monkeypatch.setattr(scanner, "extract_video_metadata", extract)
    started = asyncio.Event()
    stopped = asyncio.Event()
    events = library_watch._events

    async def observe(path):
        try:
            async for changes in events(path):
                started.set()
                yield changes
        finally:
            stopped.set()

    monkeypatch.setattr(library_watch, "_events", observe)

    async def wait_for(path, size, deleted=False):
        async with asyncio.timeout(6):
            while True:
                async with scan_database() as session:
                    row = await session.scalar(select(MediaFile).where(MediaFile.file_path == str(path)))
                    if row and row.file_size == size and (row.deleted_at is not None) == deleted:
                        return row.id
                await asyncio.sleep(0.05)

    task = asyncio.create_task(library_watch.monitor_libraries())
    try:
        await asyncio.wait_for(started.wait(), 5)
        folder = tmp_path / "incoming"
        folder.mkdir()
        (folder / "test.mkv").write_bytes(b"abc")
        movie = root / "incoming" / "test.mkv"
        async with scanner.scan_root(root):
            folder.rename(movie.parent)
            await asyncio.sleep(0.15)
            movie.write_bytes(b"abcdef")
            await asyncio.sleep(0.8)
            assert not probes
        original = await wait_for(movie, 6)
        assert probes == [movie]
        renamed = movie.rename(movie.with_name("new.mkv"))
        assert await wait_for(renamed, 6) == original
        renamed.write_bytes(b"longer file")
        assert await wait_for(renamed, 11) == original
        renamed.parent.rename(folder)
        assert await wait_for(renamed, 11, deleted=True) == original
        assert probes == [movie, renamed]
        async with scan_database() as session:
            library.watch_enabled = False
            session.add(library)
            await session.commit()
        library_watch.libraries_changed()
        await asyncio.wait_for(stopped.wait(), 3)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_watch_missing_is_limited_to_exact_folder(scan_database, tmp_path):
    folder = tmp_path / "100%_movies"
    other = tmp_path / "100%_movies_more"
    paths = [folder / "a.mkv", other / "a.mkv", tmp_path / "100xaamovies" / "b.mkv"]
    async with scan_database() as session:
        session.add_all([
            MediaFile(file_path=str(p), file_name=p.name, file_extension=".mkv", file_size=20) for p in paths
        ])
        await session.commit()
        missing = await library_watch._missing(session, {folder})
        assert [row.file_path for row in missing] == [str(paths[0])]


async def test_watch_waits_for_stable_file_even_without_second_notification(scan_database, tmp_path, monkeypatch):
    from watchfiles import Change

    async with scan_database() as session:
        library = Library(name="Movies", path=str(tmp_path))
        session.add(library)
        await session.commit()
    movie = tmp_path / "growing.mkv"
    movie.write_bytes(b"partial")
    probes = []

    async def events(root):
        yield {(Change.added, str(movie))}
        movie.write_bytes(b"complete")
        await asyncio.sleep(0.1)
        yield set()
        assert not probes
        await asyncio.sleep(0.1)
        yield set()

    monkeypatch.setattr(library_watch, "async_session_maker", scan_database)
    monkeypatch.setattr(library_watch, "_events", events)
    monkeypatch.setattr(library_watch, "_SETTLE_SECONDS", 0.05)
    monkeypatch.setattr(scanner, "extract_video_metadata", lambda path: probes.append(path) or {"duration": 120})
    await library_watch._watch(library.id, tmp_path)
    assert probes == [movie]


async def test_watcher_retries_interrupted_directory_and_preserves_pending_changes(
    scan_database, tmp_path, monkeypatch
):
    from watchfiles import Change

    async with scan_database() as session:
        library = Library(name="Movies", path=str(tmp_path))
        session.add(library)
        await session.commit()
    folder = tmp_path / "added"
    folder.mkdir()
    movies = [tmp_path / "first.mkv", folder / "second.mkv", tmp_path / "third.mkv"]
    for movie in movies:
        movie.write_bytes(b"movie")
    budget = scan_workers.video_budget
    monkeypatch.setattr(budget, "playing", False)
    collect = scanner._collect_video_files
    walks = []
    probes = []

    def interrupted(path, job_id):
        walks.append(path)
        if len(walks) == 1:
            budget.playing = True
        return collect(path, job_id)

    async def events(root):
        yield {(Change.added, str(movies[0]))}
        yield {(Change.added, str(folder))}
        assert budget.playing
        yield {(Change.added, str(movies[2]))}
        assert walks == [folder]
        assert not probes
        budget.playing = False
        await asyncio.sleep(0)
        yield set()
        monkeypatch.setattr(library_watch, "_SETTLE_SECONDS", 0)
        yield set()

    monkeypatch.setattr(library_watch, "async_session_maker", scan_database)
    monkeypatch.setattr(library_watch, "_events", events)
    monkeypatch.setattr(scanner, "_collect_video_files", interrupted)
    monkeypatch.setattr(scanner, "extract_video_metadata", lambda path: probes.append(path) or {"duration": 120})
    await library_watch._watch(library.id, tmp_path)
    assert walks == [folder, folder]
    assert sorted(probes) == sorted(movies)


async def test_global_switch_restarts_only_opted_in_libraries(scan_database, tmp_path, monkeypatch):
    async with scan_database() as session:
        settings = Settings()
        movie = Library(
            name="Movies",
            path=str(tmp_path / "movies"),
            folders=[LibraryFolder(path=str(tmp_path / "archive"), position=0)],
        )
        series = Library(name="Series", path=str(tmp_path / "series"), watch_enabled=False)
        session.add_all([settings, movie, series])
        await session.commit()

    events = asyncio.Queue()

    async def observe(key, root):
        events.put_nowait(("started", key, root))
        try:
            await asyncio.Event().wait()
        finally:
            events.put_nowait(("stopped", key, root))

    monkeypatch.setattr(library_watch, "async_session_maker", scan_database)
    monkeypatch.setattr(library_watch, "_supervise", observe)

    async def expect_both(action):
        assert {await asyncio.wait_for(events.get(), 2) for _ in range(2)} == {
            (action, movie.id, tmp_path / "movies"),
            (action, movie.id, tmp_path / "archive"),
        }

    task = asyncio.create_task(library_watch.monitor_libraries())
    try:
        await expect_both("started")
        for enabled, action in [(False, "stopped"), (True, "started")]:
            async with scan_database() as session:
                settings.library_watch_enabled = enabled
                session.add(settings)
                await session.commit()
            library_watch.libraries_changed()
            await expect_both(action)
        assert events.empty()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def test_bulk_index_survives_restart_and_playback_jumps_queue(scan_database, tmp_path, monkeypatch):
    folder = tmp_path / "Shows"
    show = folder / "Example (2020)"
    show.mkdir(parents=True)
    for season in range(1, 3):
        for number in range(1, 51):
            (show / f"Example S{season:02d}E{number:02d}.mkv").touch()
    anime = folder / "Absolute"
    anime.mkdir()
    (anime / "[Group] Absolute - 012 [1080p].mkv").touch()
    monkeypatch.setitem(activity.queues, "probe", activity.QueueProgress())
    monkeypatch.setattr(scan_workers.video_budget, "configured", 1)
    async with scan_database() as session:
        library = Library(name="TV", path=str(folder), library_type="tv_show")
        session.add(library)
        await session.commit()
        with patch.object(scanner, "extract_video_metadata") as probe:
            assert (await scanner.scan_library_path(session, library))["new"] == 101
            probe.assert_not_called()
    async with scan_database() as session:
        assert dict((await session.execute(select(MediaItem.kind, func.count()).group_by(MediaItem.kind))).all()) == {
            "series": 2,
            "season": 2,
            "episode": 101,
        }
        absolute = await session.scalar(
            select(MediaItem).where(MediaItem.kind == "episode", MediaItem.season_number.is_(None))
        )
        assert absolute.episode_number == 12 and absolute.order_confirmed
        ids = list(await session.scalars(select(MediaFile.id).order_by(MediaFile.id)))
        target = ids[-1]
        assert await session.scalar(select(func.count()).select_from(MediaItemFile)) == 101
        marker = object()
        scan_workers.indexing.add(marker)
        try:
            assert await probe_queue.process_probes(scan_database) == 0
            assert await engine._claim(scan_database) is None
            with patch.object(
                scanner, "extract_video_metadata", return_value={"duration": 99, "audio_tracks": [{"codec": "aac"}]}
            ) as probe:
                await probe_queue.ensure_probed(session, target)
                await probe_queue.ensure_probed(session, target)
                probe.assert_called_once()
        finally:
            scan_workers.indexing.remove(marker)
        assert (await session.get(MediaFile, target)).duration == 99
        assert await session.scalar(select(AudioTrack.codec).where(AudioTrack.media_file_id == target)) == "aac"
        wanted = await session.scalar(select(MediaItemFile.item_id).where(MediaItemFile.media_file_id == ids[-2]))
        scan_workers.prioritize_item(wanted)
    with patch.object(scanner, "extract_video_metadata", return_value={"duration": 88}):
        assert await probe_queue.process_probes(scan_database) == 1
    async with scan_database() as session:
        assert (await session.get(MediaFile, ids[-2])).duration == 88
        assert (await session.get(MediaFile, ids[0])).pending_probe
    task = next(t for t in activity.snapshot(True).tasks if t.id == "probe")
    assert (task.processed, task.total) == (1, 100)


async def test_probe_rejects_stale_results_and_waits_for_duration(scan_database, tmp_path, monkeypatch):
    monkeypatch.setitem(activity.queues, "probe", activity.QueueProgress())
    path = tmp_path / "Movie (2000).mkv"
    path.touch()
    async with scan_database() as session:
        session.add(Library(name="Films", path=str(tmp_path)))
        await session.commit()
        file = MediaFile(
            file_path=str(path), file_name=path.name, file_extension=".mkv", file_size=0, pending_probe="old"
        )
        await scanner.index_new_files(session, [file])
        assert await engine._claim(scan_database) is None
        file.pending_probe = "replacement"
        await session.commit()
        with patch.object(scanner, "extract_video_metadata", return_value={"duration": 10}):
            await probe_queue._analyze(scan_database, file.id, "old", path)
        await session.refresh(file)
        assert file.pending_probe == "replacement" and file.duration is None
        with patch.object(scanner, "extract_video_metadata", return_value={"duration": 120}):
            await probe_queue.process_probes(scan_database)
        job = await engine._claim(scan_database)
        assert job is not None and job.duration == 120


async def test_secondary_images_resume_without_episode_compression(scan_database, monkeypatch):
    async def download(source, path, http, *, episode):
        await asyncio.sleep(0)
        assert not episode
        return ("poster.jpg", "hash", source)

    monkeypatch.setattr(engine, "_one_artwork", download)
    proposal = MetadataProposal(
        "season", fields={"title": "Second"}, artwork={"poster": "https://image.tmdb.org/poster.jpg"}
    )
    assert not await engine._prepare_artwork(proposal, None, defer_secondary=True)
    async with scan_database() as session:
        season = MediaItem(kind="season", title="Test")
        session.add(season)
        await session.flush()
        await engine._save_proposal(session, season, proposal, season.generation, season.revision)
        await session.commit()
    assert await engine.process_episode_images(scan_database) == 1
    async with scan_database() as session:
        assert await session.scalar(select(Artwork.role)) == "poster"


@pytest.mark.parametrize(("episode", "expected"), [("S01E01", {(1, 1): 1200}), ("S01E01-E02", {})])
async def test_bulk_series_retries_after_episode_probes(scan_database, tmp_path, episode, expected):
    folder = tmp_path / "Ghosts (US) (2021)"
    folder.mkdir()
    path = folder / f"Ghosts {episode}.mkv"
    path.touch()
    async with scan_database() as session:
        library = Library(name="Shows", path=str(tmp_path), library_type="tv_show")
        session.add(library)
        await session.commit()
        await scanner._scan_batch(
            session, [(path, "", "")], dict.fromkeys(("new", "restored", "updated", "failed"), 0), None, {}, bulk=True
        )
    job = await engine._claim(scan_database)
    assert job and job.pending_episodes and job.source.title == "Ghosts (US)"
    await engine._record_failure(
        scan_database, job.id, job.item, engine.IdentificationRequired("ambiguous"), pending_episodes=True
    )
    assert await engine._claim(scan_database) is None
    with patch.object(scanner, "extract_video_metadata", return_value={"duration": 1200}):
        assert await probe_queue.process_probes(scan_database) == 1
    retry = await engine._claim(scan_database)
    assert retry and retry.id == job.id and retry.episode_durations == expected


@pytest.mark.parametrize(
    ("folder_name", "old_title"),
    [
        ("Ghosts (US) (2021)", "Ghosts (US"),
        ("Ghosts (USA) (2021)", "Ghosts (USA"),
        ("Ghosts (2021) (US)", "Ghosts"),
    ],
)
async def test_country_suffix_keeps_editions_separate_after_localization(
    scan_database, tmp_path, folder_name, old_title
):
    async with scan_database() as session:
        library = Library(name="Shows", path=str(tmp_path), library_type="tv_show")
        session.add(library)
        await session.flush()
        legacy = MediaItem(
            kind="series",
            metadata_library_id=library.id,
            title="Ghosts",
            provider_data={"directory": str(tmp_path / folder_name), "discovery": {"title": old_title, "year": 2021}},
        )
        session.add(legacy)
        await session.commit()
        paths = []
        for name in (folder_name, "Ghosts (FR) (2021)"):
            folder = tmp_path / name
            folder.mkdir()
            path = folder / "Ghosts S01E01.mkv"
            path.touch()
            paths.append((path, "", ""))
        await scanner._scan_batch(
            session, paths, dict.fromkeys(("new", "restored", "updated", "failed"), 0), None, {}, bulk=True
        )
        series = list(await session.scalars(select(MediaItem).where(MediaItem.kind == "series").order_by(MediaItem.id)))
        assert [s.title for s in series] == ["Ghosts", "Ghosts (FR)"]
        linked = await session.execute(
            select(MediaFile.file_path, MediaItem.series_id)
            .select_from(MediaItemFile)
            .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
            .join(MediaFile, MediaFile.id == MediaItemFile.media_file_id)
        )
        assert dict(linked.all()) == {str(paths[0][0]): legacy.id, str(paths[1][0]): series[1].id}
