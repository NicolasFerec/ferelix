"""Integration boundaries for scan admission, fallback images and scheduled refreshes."""

import asyncio
import threading
from datetime import timedelta
from email.message import Message
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.error import HTTPError

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import Artwork, Library, MediaFile, MediaItem, MediaItemFile, MediaView, MetadataJob, UserItemState
from app.models.metadata import EpisodeArtworkJob
from app.services import metadata_jobs, scan_workers, thumbnails
from app.services.item_catalogue import item_cards
from app.services.item_discovery import recover_misclassified_episodes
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
        entry("unmatched", 10, metadata_status="needs_identification", provider_data={"unmatched_count": 3}),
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


async def test_retry_legacy_ambiguities_once_and_report_misplaced_episodes(
    db_session, monkeypatch, test_library, client, admin_auth_headers
):
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    monkeypatch.setattr(metadata_jobs, "async_session_maker", factory)
    now = utcnow()
    legacy = "Choose the matching work; automatic identification is ambiguous"
    for title in ("Movie", "Detached", "Locked", "Modern", "Manual", "Deleted", "Show - S01E01", "Show.s02e02"):
        episode = title.startswith("Show")
        item = MediaItem(
            kind="movie",
            metadata_library_id=test_library.id,
            title=title,
            metadata_status="needs_identification",
            locked=title == "Locked",
            provider_data={"year": None if episode else 2015, "unmatched_count": 4, "detached": title == "Detached"},
        )
        file = MediaFile(
            file_name=title,
            file_path=f"{test_library.path}/{title}.mkv",
            duration=6000,
            file_size=10,
            file_extension=".mkv",
            deleted_at=now if title == "Deleted" else None,
        )
        db_session.add_all([file, item])
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
        db_session.add(
            MetadataJob(
                item_id=item.id,
                generation=0,
                status="needs_identification",
                manual=title == "Manual",
                error="No unique title, release year and runtime" if title == "Modern" else legacy,
                updated_at=now - timedelta(days=40 if episode else 0),
            )
        )
    await db_session.commit()
    response = await client.get("/api/v1/dashboard/libraries", headers=admin_auth_headers)
    assert response.json()[0]["suspected_episodes"] == 2
    assert await metadata_jobs.enqueue_due_metadata() == 1
    claim = await engine._claim(factory)
    assert claim and claim.item.title == "Movie" and claim.duration == 6000
    await engine._record_failure(
        factory, claim.id, claim.item, engine.IdentificationRequired("No unique title, release year and runtime")
    )
    assert await metadata_jobs.enqueue_due_metadata() == 0


async def test_nested_tv_rescan_recovers_single_episodes_without_resetting_progress(db_session, tmp_path, test_user):
    parent = Library(name="Mixed", path=str(tmp_path))
    db_session.add(parent)
    await db_session.flush()
    tv_root = tmp_path / "TV"
    items = []
    for name in (
        "Show.S01E01",
        "Show.S02E02",
        "Show.S01E03-E04",
        "Show.S01E05",
        "Show.S01E06",
        "Show.S01E07",
        "Show.S01E08",
    ):
        path = tv_root / "Show (2020)" / (name + ".mkv")
        file = MediaFile(file_name=path.name, file_path=str(path), file_size=10, file_extension=".mkv")
        item = MediaItem(
            kind="movie", title=name, metadata_library_id=parent.id, metadata_status="needs_identification"
        )
        db_session.add_all([file, item])
        await db_session.flush()
        db_session.add(MediaItemFile(media_file_id=file.id, item_id=item.id))
        items.append(item)
    items[3].provider_ids = {"tmdb": "30"}
    items[4].provider_data = {"detached": True}
    items[5].locked_fields = ["overview"]
    items[6].locked = True
    tv = Library(name="TV", path=str(tv_root), library_type="tv_show")
    db_session.add(tv)
    link = await db_session.scalar(select(MediaItemFile).where(MediaItemFile.item_id == items[0].id))
    db_session.add(
        MediaView(user_id=test_user.id, media_file_id=link.media_file_id, position_seconds=120, resume_active=True)
    )
    db_session.add(UserItemState(user_id=test_user.id, item_id=items[0].id, state_revision=4))
    await db_session.commit()
    assert await recover_misclassified_episodes(db_session, parent) == 0
    assert await recover_misclassified_episodes(db_session, tv) == 2
    assert await recover_misclassified_episodes(db_session, tv) == 0
    assert [(i.kind, i.season_number, i.episode_number) for i in items[:2]] == [("episode", 1, 1), ("episode", 2, 2)]
    assert items[0].series_id == items[1].series_id and items[0].parent_id != items[1].parent_id
    assert all(i.metadata_library_id == tv.id for i in items[:2])
    assert all(i.kind == "movie" for i in items[2:])
    await db_session.refresh(link)
    assert link.item_id == items[0].id
    assert (
        await db_session.scalar(select(MediaView.position_seconds).where(MediaView.media_file_id == link.media_file_id))
        == 120
    )
    assert (
        await db_session.scalar(select(UserItemState.state_revision).where(UserItemState.item_id == items[0].id)) == 4
    )
    assert list(await db_session.scalars(select(MetadataJob.item_id))) == [items[0].series_id]
