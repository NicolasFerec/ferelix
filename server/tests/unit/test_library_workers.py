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

from app.models import Artwork, Library, MediaFile, MediaItem, MediaItemFile, MetadataJob
from app.models.metadata import EpisodeArtworkJob
from app.services import metadata_jobs, scan_workers, thumbnails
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
