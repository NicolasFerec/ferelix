"""Integration boundaries for scan admission, fallback images and scheduled refreshes."""

import asyncio
import threading
from datetime import timedelta
from email.message import Message
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.error import HTTPError

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import Artwork, Library, MediaFile, MediaItem, MediaItemFile, MetadataJob, Settings
from app.models.metadata import EpisodeArtworkJob
from app.services import activity, metadata_jobs, scan_workers, settings, thumbnails
from app.services.item_catalogue import item_cards
from app.services.metadata import editor, engine, http, queue
from app.services.metadata.http import utcnow
from app.services.metadata.types import ProviderUnavailable


def test_cpu_topology_and_docker_quota(monkeypatch):
    monkeypatch.setattr(scan_workers.os, "sched_getaffinity", lambda _: set(range(16)), raising=False)
    exposed = {"isolated": "", "cpu.max": "max 100000"}

    def read(name):
        if name.endswith("thread_siblings_list"):
            return str(int(name.split("/")[-3][3:]) % 8)
        return exposed[name.split("/")[-1]]

    monkeypatch.setattr(scan_workers, "_read", read)
    auto = scan_workers.automatic_workers.__wrapped__
    assert auto() == 4
    exposed["isolated"] = "2-7,10-15"
    assert auto() == 2
    exposed["cpu.max"] = "150000 100000"
    assert auto() == 1


async def test_live_limit_and_cancellation_do_not_release_running_process():
    budget = scan_workers.VideoBudget()
    budget.configure(4)
    budget.playback(True)
    assert budget.limit == 2
    budget.playback(False)
    assert budget.limit == 4
    budget.configure(1)
    release = threading.Event()
    entered = threading.Event()

    def block():
        entered.set()
        release.wait(5)

    first = asyncio.create_task(budget.run(block))
    assert await asyncio.to_thread(entered.wait, 3)
    first.cancel()
    second = asyncio.create_task(budget.run(lambda: 42))
    try:
        await asyncio.sleep(0.02)
        assert not second.done()
        budget.configure(2)
        assert await asyncio.wait_for(second, 2) == 42
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await first
    assert budget.active == 0


async def linked(db_session, tmp_path, kind):
    library = Library(path=str(tmp_path), name="Example")
    file = MediaFile(file_path=str(tmp_path / "file.mkv"), file_name="file.mkv", file_size=10, file_extension=".mkv")
    series = MediaItem(title="Show", kind="series")
    db_session.add_all([library, file, series])
    await db_session.flush()
    item = MediaItem(
        kind=kind, title="film", metadata_library_id=library.id, series_id=series.id if kind == "episode" else None
    )
    db_session.add(item)
    await db_session.flush()
    db_session.add(MediaItemFile(media_file_id=file.id, item_id=item.id))
    await db_session.commit()
    return file, item


@pytest.mark.parametrize(("kind", "role"), [("episode", "backdrop"), ("movie", "poster")])
async def test_no_capture_before_identification_or_when_art_exists(db_session, tmp_path, monkeypatch, kind, role):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    file, item = await linked(db_session, tmp_path, kind)
    job = MetadataJob(item_id=item.series_id or item.id, generation=0)
    db_session.add(job)
    await db_session.commit()
    monkeypatch.setattr(thumbnails, "generate_video_thumbnail", lambda *_: pytest.fail("Unexpected FFmpeg"))
    assert await thumbnails.thumbnail_for_file(db_session, file.id) is None
    assert (await item_cards(db_session, 1, [item.id]))[0].poster_url is None
    job.status = "done"
    if kind == "episode":
        db_session.add(
            Artwork(item_id=item.series_id, role="poster", path="artwork/series.webp", sha256="x", source="tmdb")
        )
        pending = EpisodeArtworkJob(
            item_id=item.id, generation=0, revision=0, mode="unlocked", source="https://image.tmdb.org/still.jpg"
        )
        db_session.add(pending)
        await db_session.commit()
        assert await thumbnails.thumbnail_for_file(db_session, file.id) is None
        await db_session.delete(pending)
    image = tmp_path / "artwork" / "image.webp"
    image.parent.mkdir()
    image.touch()
    db_session.add(Artwork(item_id=item.id, role=role, path="artwork/image.webp", sha256="x", source="tmdb"))
    await db_session.commit()
    assert await thumbnails.thumbnail_for_file(db_session, file.id) == image
    assert (await item_cards(db_session, 1, [item.id]))[0].poster_url == f"/api/v1/items/{item.id}/images/{role}?v=x"


async def test_two_requests_share_one_capture(db_session, tmp_path, monkeypatch):
    file, item = await linked(db_session, tmp_path, "movie")
    item.metadata_status = "needs_identification"
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    calls = []
    image = tmp_path / "fallback.webp"

    def capture(*args):
        calls.append(args)
        threading.Event().wait(0.1)
        image.touch()
        return str(image)

    monkeypatch.setattr(thumbnails, "generate_video_thumbnail", capture)

    async def get():
        async with factory() as session:
            return await thumbnails.thumbnail_for_file(session, file.id)

    assert await asyncio.gather(get(), get()) == [image, image]
    assert len(calls) == 1
    await db_session.refresh(file)
    assert file.thumbnail_path == str(image)


@pytest.mark.parametrize("failure", [ProviderUnavailable("offline"), SyntaxError("broken image")])
async def test_deferred_image_retries_and_respects_new_lock(db_session, tmp_path, monkeypatch, failure):
    _file, item = await linked(db_session, tmp_path, "episode")
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    job = EpisodeArtworkJob(
        item_id=item.id, revision=0, generation=0, source="https://image.tmdb.org/s.jpg", mode="unlocked"
    )
    db_session.add(job)
    await db_session.commit()

    monkeypatch.setattr(engine, "_one_artwork", AsyncMock(side_effect=failure))
    assert await engine.process_episode_images(factory) == 1
    await db_session.refresh(job)
    assert job.attempts == 1 and job.next_attempt_at > utcnow()
    assert await engine.process_episode_images(factory) == 0
    job.next_attempt_at = utcnow()
    item.locked_fields = ["backdrop"]
    item.revision += 1
    await db_session.commit()

    monkeypatch.setattr(engine, "_one_artwork", AsyncMock(return_value=("artwork/still.webp", "hash", "test")))
    assert await engine.process_episode_images(factory) == 1
    assert await db_session.scalar(select(Artwork.id)) is None
    assert await db_session.scalar(select(EpisodeArtworkJob.item_id)) is None


def test_metadata_and_transcode_cleanup_intervals(monkeypatch):
    scheduler = Mock()
    monkeypatch.setattr(settings.video_budget, "configure", Mock())
    settings.initialize_scheduler_jobs(
        scheduler,
        Settings(
            scan_workers=1,
            library_scan_interval_minutes=30,
            cleanup_schedule_hour=3,
            cleanup_schedule_minute=0,
            cleanup_grace_period_days=7,
        ),
    )
    scheduler.add_job.assert_any_call(
        settings.cleanup_transcode_files_job, "interval", minutes=30, id="transcode_cleanup", replace_existing=True
    )
    scheduler.add_job.assert_any_call(
        metadata_jobs.metadata_tick,
        "interval",
        hours=2,
        id="metadata_catalogue",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )


async def test_scheduled_refresh_queues_all_due_batches_once(db_session, monkeypatch, test_library):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    monkeypatch.setattr(metadata_jobs, "async_session_maker", factory)
    db_session.add_all([
        MediaItem(
            kind="movie", title=str(i), metadata_library_id=test_library.id, updated_at=utcnow() - timedelta(days=100)
        )
        for i in range(45)
    ])
    await db_session.commit()
    await metadata_jobs.metadata_tick()
    assert len((await db_session.scalars(select(MetadataJob.item_id))).all()) == 45
    assert await metadata_jobs.enqueue_due_metadata() == 0


async def test_refresh_cutoffs(db_session, monkeypatch, test_library):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    monkeypatch.setattr(metadata_jobs, "async_session_maker", factory)
    now = utcnow()

    def entry(title, days, kind="movie", **kw):
        return MediaItem(
            kind=kind, title=title, metadata_library_id=test_library.id, updated_at=now - timedelta(days=days), **kw
        )

    db_session.add_all([
        entry("recent", 8, release_date=now.date()),
        entry("old", 40, release_date=now.date() - timedelta(days=400)),
        entry("classic", 91, release_date=now.date() - timedelta(days=400)),
        entry("locked", 100, locked=True),
        entry("detached", 100, metadata_status="needs_identification", provider_data={"detached": True}),
        entry("active", 2, "series"),
        entry("ended", 20, "series", provider_data={"series_ended": True}),
        entry("overdue", 31, "series", provider_data={"series_ended": True}),
        entry("unmatched", 100, metadata_status="needs_identification"),
    ])
    await db_session.commit()
    assert await metadata_jobs.enqueue_due_metadata() == 4
    assert set(await db_session.scalars(select(MediaItem.title).join(MetadataJob))) == {
        "active",
        "recent",
        "overdue",
        "classic",
    }
    assert await metadata_jobs.enqueue_due_metadata() == 0


async def test_tmdb_429_pauses_shared_gate(monkeypatch):
    gate = http.RequestGate()
    monkeypatch.setitem(http._tmdb, "api.themoviedb.org", gate)

    def fetch(url):
        headers = Message()
        headers["Retry-After"] = "42"
        raise ProviderUnavailable("limited") from HTTPError(url, 429, "", headers, None)

    with pytest.raises(ProviderUnavailable):
        await http.paced_download(fetch, "https://api.themoviedb.org/3/movie/1")
    assert 40 < gate.next_request - http.time.monotonic() <= 42
    assert await http.paced_download(lambda _: b"ok", "https://image.tmdb.org/image") == b"ok"


@pytest.mark.parametrize(
    ("retry_after", "delay"), [("3", 3), ("bad", 1), ("0", 1), (None, 1), ("Thu, 01 Jan 1970 00:00:04 GMT", 4)]
)
async def test_tmdb_only_waits_on_429(monkeypatch, retry_after, delay):
    now = 0
    calls = []
    url = "https://api.themoviedb.org/3/movie/1"
    monkeypatch.setitem(http._tmdb, "api.themoviedb.org", http.RequestGate())
    monkeypatch.setattr(http, "time", SimpleNamespace(monotonic=lambda: now, time=lambda: now))

    async def sleep(seconds):
        nonlocal now
        await asyncio.sleep(0)
        now += seconds

    monkeypatch.setattr(http, "asyncio", SimpleNamespace(sleep=sleep, to_thread=asyncio.to_thread))

    def fetch(url):
        calls.append(now)
        if len(calls) == 2:
            headers = Message()
            if retry_after:
                headers["Retry-After"] = retry_after
            raise ProviderUnavailable("busy") from HTTPError(url, 429, "", headers, None)
        return b"ok"

    for _ in range(3):
        assert await http.paced_download(fetch, url) == b"ok"
    assert calls == [0, 0, delay, delay]


async def test_manual_refresh_priority_survives_queue_and_respects_due_time(db_session):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    first, second, third, fourth = [MediaItem(title=str(i), kind="movie") for i in range(4)]
    db_session.add_all([first, second, third, fourth])
    await db_session.flush()
    background = await queue.enqueue_metadata(db_session, first, force=True)
    delayed = await editor.refresh_metadata(db_session, second.id, second.revision)
    delayed.next_attempt_at = utcnow() + timedelta(hours=1)
    manual = await editor.refresh_metadata(db_session, third.id, third.revision, mode="missing")
    identified = await editor.identify_metadata(db_session, fourth.id, fourth.revision, "tmdb", "27")
    await db_session.commit()
    for expected in [manual, identified, background]:
        claimed = await engine._claim(factory)
        assert claimed and claimed.id == expected.id
    assert await engine._claim(factory) is None


async def test_manual_still_overtakes_pending_images(db_session, monkeypatch):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    for i in range(4):
        item = MediaItem(title=str(i), kind="episode")
        db_session.add(item)
        await db_session.flush()
        db_session.add(
            EpisodeArtworkJob(item_id=item.id, generation=0, revision=0, source=str(i), mode="unlocked", manual=i == 3)
        )
    await db_session.commit()
    run = AsyncMock()
    monkeypatch.setattr(engine, "_episode_image", run)
    assert await engine.process_episode_images(factory) == 3
    assert [call.args[0].source for call in run.call_args_list] == ["3", "0", "1"]


async def test_shared_episode_file_captures_only_for_uncovered_episode(db_session, tmp_path, monkeypatch):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    file, first = await linked(db_session, tmp_path, "episode")
    second = MediaItem(
        kind="episode", title="Second", series_id=first.series_id, metadata_library_id=first.metadata_library_id
    )
    db_session.add(second)
    await db_session.flush()
    db_session.add(MediaItemFile(media_file_id=file.id, item_id=second.id, position=1))
    (tmp_path / "artwork").mkdir()
    (tmp_path / "artwork/first.webp").touch()
    db_session.add(Artwork(item_id=first.id, role="backdrop", path="artwork/first.webp", sha256="first", source="tmdb"))
    pending = EpisodeArtworkJob(item_id=second.id, generation=0, revision=0, source="pending", mode="unlocked")
    db_session.add(pending)
    await db_session.commit()
    assert await thumbnails.thumbnail_for_file(db_session, file.id) is None
    await db_session.delete(pending)
    await db_session.commit()
    fallback = tmp_path / "fallback.webp"
    fallback.touch()
    monkeypatch.setattr(thumbnails, "generate_video_thumbnail", lambda *_: str(fallback))
    assert await thumbnails.thumbnail_for_file(db_session, file.id) == fallback
    await db_session.refresh(file)
    cards = await item_cards(db_session, 1, [first.id, second.id])
    assert cards[0].poster_url == f"/api/v1/items/{first.id}/images/backdrop?v=first"
    assert cards[1].poster_url == f"/api/v1/media/{file.id}/thumbnail"
    assert await thumbnails.thumbnail_for_file(db_session, file.id) == fallback


async def test_long_tmdb_pause_defers_queued_work_without_sleeping_or_charging_attempts(db_session, monkeypatch):
    gate = http.RequestGate()
    monkeypatch.setitem(http._tmdb, "api.themoviedb.org", gate)
    gate.throttle("600")
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    item = MediaItem(kind="movie", title="Queued")
    db_session.add(item)
    job = await queue.enqueue_metadata(db_session, item)
    job.attempts = 4
    await db_session.commit()

    async def fetch(*args, **kwargs):
        return await http.paced_download(lambda _: pytest.fail("TMDB paused"), "https://api.themoviedb.org/3/movie/1")

    with pytest.raises(http.ProviderPaused):
        await asyncio.wait_for(fetch(), 1)
    monkeypatch.setattr(engine, "_fetch", fetch)
    assert await asyncio.wait_for(engine.process_metadata_jobs(session_factory=factory), 2) == 0
    await db_session.refresh(job)
    assert job.status == "pending" and job.attempts == 4
    assert 590 < (job.next_attempt_at - utcnow()).total_seconds() <= 600


async def test_image_pause_defers_still_and_poster(db_session, tmp_path, monkeypatch):
    _, episode = await linked(db_session, tmp_path, "episode")
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    still = EpisodeArtworkJob(item_id=episode.id, generation=0, revision=0, source="still", mode="unlocked", attempts=4)
    movie = MediaItem(kind="movie", title="Poster")
    db_session.add_all([still, movie])
    job = await queue.enqueue_metadata(db_session, movie)
    await db_session.commit()
    deadline = utcnow() + timedelta(minutes=10)
    monkeypatch.setattr(engine, "_one_artwork", AsyncMock(side_effect=http.ProviderPaused(deadline)))
    proposal = engine.MetadataProposal("movie", {"title": "Poster"}, artwork={"poster": "image"})
    monkeypatch.setattr(engine, "_fetch", AsyncMock(return_value=proposal))
    await engine.process_metadata_jobs(session_factory=factory)
    await engine.process_episode_images(factory)
    await db_session.refresh(job)
    await db_session.refresh(still)
    assert job.next_attempt_at == still.next_attempt_at == deadline
    assert job.status == "pending" and job.attempts == 0 and still.attempts == 4


async def test_deferred_episode_export_survives_failed_write_without_redownloading(db_session, tmp_path, monkeypatch):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    _, item = await linked(db_session, tmp_path, "episode")
    library = await db_session.get(Library, item.metadata_library_id)
    library.metadata_export_nfo = True
    job = EpisodeArtworkJob(item_id=item.id, generation=0, revision=0, source="still", mode="unlocked", manual=True)
    db_session.add(job)
    await db_session.commit()
    download = AsyncMock(return_value=("artwork/still.webp", "hash", "tmdb"))
    monkeypatch.setattr(engine, "_one_artwork", download)
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    assert await engine.process_episode_images(factory) == 1
    await db_session.refresh(job)
    assert job.mode == "export" and job.manual
    assert await db_session.scalar(select(Artwork.id))
    await db_session.commit()
    with monkeypatch.context() as patch:
        patch.setattr(engine, "export_metadata_nfo", AsyncMock(side_effect=OSError("share offline")))
        assert await engine.process_episode_images(factory) == 1
    await db_session.refresh(job)
    assert job.attempts == 1 and job.next_attempt_at > utcnow()
    job.next_attempt_at = utcnow()
    await db_session.commit()
    assert await engine.process_episode_images(factory) == 1
    assert "artwork/still.webp" in (tmp_path / "file.nfo").read_text()
    assert await db_session.scalar(select(EpisodeArtworkJob.item_id)) is None
    download.assert_awaited_once()


async def test_upgrade_movie_preview_on_access(db_session, tmp_path, monkeypatch):
    file, item = await linked(db_session, tmp_path, "movie")
    old = tmp_path / ("a" * 64 + ".webp")
    old.touch()
    file.thumbnail_path = str(old)
    item.metadata_status = "needs_identification"
    await db_session.commit()
    new = tmp_path / ("v2-" + "b" * 64 + ".webp")

    def capture(path, duration, portrait):
        assert portrait
        new.touch()
        return str(new)

    monkeypatch.setattr(thumbnails, "generate_video_thumbnail", capture)
    assert await thumbnails.thumbnail_for_file(db_session, file.id) == new
    await db_session.refresh(file)
    assert file.thumbnail_path == str(new)


async def test_dashboard_warns_about_unmatched_episodes_in_movie_libraries(
    db_session, test_library, client, admin_auth_headers
):
    for title in ("Movie", "Show - S01E01", "Show.s02e02", "Deleted S01E03", "Detached S01E04"):
        item = MediaItem(
            kind="movie",
            metadata_library_id=test_library.id,
            title=title,
            metadata_status="needs_identification",
            provider_data={"detached": title.startswith("Detached")},
        )
        file = MediaFile(
            file_name=title,
            file_path=f"{test_library.path}/{title}.mkv",
            file_size=10,
            file_extension=".mkv",
            deleted_at=utcnow() if title.startswith("Deleted") else None,
        )
        db_session.add_all([file, item])
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
    await db_session.commit()
    response = await client.get("/api/v1/dashboard/libraries", headers=admin_auth_headers)
    assert response.json()[0]["suspected_episodes"] == 2


async def test_thumbnail_progress_includes_waiting_files(db_session, tmp_path, monkeypatch):
    for i in range(4):
        await linked(db_session, tmp_path / str(i), "movie")
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    monkeypatch.setattr(thumbnails, "async_session_maker", factory)
    monkeypatch.setattr(thumbnails, "_cursor", 0)
    monkeypatch.setattr(thumbnails, "video_budget", SimpleNamespace(limit=1, playing=False))
    seen = []

    def capture(file, portrait, depth):
        task = next(t for t in activity.snapshot(True).tasks if t.id == "thumbnail")
        seen.append((task.processed, task.total, task.count))
        assert not activity.snapshot(False).tasks

    monkeypatch.setattr(thumbnails, "_capture", AsyncMock(side_effect=capture))
    assert await thumbnails.fill_thumbnails() == 4
    assert seen == [(0, 4, 4), (1, 4, 3), (2, 4, 2), (3, 4, 1)]
    assert not any(t.id == "thumbnail" for t in activity.snapshot(True).tasks)


async def test_metadata_progress_counts_ready_work_by_mode(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(activity, "queues", {key: activity.QueueProgress() for key in activity.queues})
    for i, mode in enumerate(["export", "unlocked", "unlocked", "unlocked"]):
        _, item = await linked(db_session, tmp_path / str(i), "movie")
        job = MetadataJob(item_id=item.id, generation=item.generation, mode=mode)
        if i == 3:
            job.next_attempt_at = utcnow() + timedelta(days=1)
        db_session.add(job)
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    assert await engine._claim(factory)
    assert {t.id: t.total for t in activity.snapshot(True).tasks} == {"metadata": 2, "export": 1}


async def test_playback_yields_background_io_but_not_technical_cleanup(monkeypatch):
    maintenance = AsyncMock()
    cleanup = AsyncMock(return_value=4)
    monkeypatch.setattr(settings, "maintain_storage", maintenance)
    monkeypatch.setattr(settings, "cleanup_deleted_media", AsyncMock(return_value=1))
    monkeypatch.setattr(
        "app.services.transcoder.get_transcoder", lambda: SimpleNamespace(cleanup_transcode_files=cleanup)
    )
    budget = scan_workers.video_budget
    budget.playback(True)
    work = asyncio.create_task(settings.database_maintenance(30))
    try:
        await asyncio.sleep(0)
        maintenance.assert_not_awaited()
        assert await settings.cleanup_transcode_files_job() == 4
        assert await budget.run(lambda: 42) == 42
    finally:
        budget.playback(False)
    assert await asyncio.wait_for(work, 2) == 1
    maintenance.assert_awaited_once_with(30)


async def test_concurrent_playback_wins_over_stale_idle_poll():
    from app.services.playback_priority import refresh_playback_priority

    async def stale_result(_query):
        await asyncio.sleep(0)
        scan_workers.video_budget.playback(True)

    await refresh_playback_priority(Mock(scalar=stale_result))
    assert scan_workers.video_budget.playing


def test_analysis_default_has_no_restricted_hours():
    from app.models.segments import AnalysisConfig
    from app.services.segments.queue import at_night

    assert all(at_night(AnalysisConfig(), hour) for hour in range(24))


async def test_playback_interrupts_directory_walk_without_marking_files_deleted(
    tmp_path, monkeypatch, test_library, db_session
):
    from app.services import scanner

    test_library.path = str(tmp_path)
    path = tmp_path / "Film.mkv"
    path.touch()
    file = MediaFile(file_path=str(path), file_name=path.name, file_size=1, file_extension=".mkv")
    db_session.add(file)
    await db_session.commit()
    real_collect = scanner._collect_roots
    calls = []

    def interrupt_once(library, job_id):
        calls.append(job_id)
        if len(calls) == 1:
            scan_workers.video_budget.playback(True)
        return real_collect(library, job_id)

    monkeypatch.setattr(scanner, "_collect_roots", interrupt_once)
    monkeypatch.setattr(scanner, "index_entries", AsyncMock())
    task = asyncio.create_task(scanner.scan_library_path(db_session, test_library))
    try:
        async with asyncio.timeout(2):
            while not scan_workers.video_budget.playing:
                await asyncio.sleep(0.01)
        assert not task.done()
    finally:
        scan_workers.video_budget.playback(False)
    stats = await asyncio.wait_for(task, 2)
    assert len(calls) == 2
    assert not stats["deleted"]
    assert file.deleted_at is None
