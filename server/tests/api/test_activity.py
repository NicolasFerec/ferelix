"""Live activity must follow catalogue visibility and job lifetimes."""

import asyncio
import json
from collections import deque

import pytest
from fastapi import WebSocket
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import MediaFile, MediaItem, MediaItemFile, PlaybackSession
from app.routers.v1 import activity as routes
from app.services import activity, jobs


def test_background_activity_survives_history_eviction_until_interrupted(monkeypatch):
    monkeypatch.setattr(jobs, "_JOB_EXECUTION_HISTORY", deque(maxlen=0))
    run = jobs.start_background_run("segment_credits", "activity.segment_credits", "Credits detection")
    try:
        assert not jobs.get_job_history()
        assert any(task.id == run.job_id for task in activity.snapshot(True).tasks)
        assert not activity.snapshot(False).tasks
    finally:
        jobs.finish_background_run(run, interrupted=True)
    assert not any(task.id == run.job_id for task in activity.snapshot(True).tasks)


async def test_activity_visibility(client, db_session, auth_headers, admin_auth_headers, test_library, monkeypatch):
    url = "/api/v1/activity"
    assert (await client.get(url)).status_code == 401
    series = MediaItem(kind="series", title="Series", metadata_library_id=test_library.id)
    db_session.add(series)
    await db_session.flush()
    episode = MediaItem(kind="episode", title="Episode", series_id=series.id, metadata_library_id=test_library.id)
    file = MediaFile(
        file_path=f"{test_library.path}/video.mkv", file_name="video.mkv", file_extension=".mkv", file_size=42
    )
    db_session.add_all([episode, file])
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=episode.id, media_file_id=file.id))
    await db_session.commit()
    job = jobs.JobState(
        "scan",
        "jobs.names.scan_library",
        "Library Scanner: TV",
        status="running",
        files_total=10,
        files_processed=3,
        current_file=file.file_path,
    )
    monkeypatch.setattr(jobs, "_JOB_STATES", {job.id: job})
    with activity.track("thumbnail", file_id=file.id):
        admin = await client.get(url, headers=admin_auth_headers)
        assert file.file_path not in admin.text
        assert [(t["id"], t["processed"], t["total"]) for t in admin.json()["tasks"]] == [
            ("scan", 3, 10),
            ("thumbnail", None, None),
        ]
        data = (await client.get(url, headers=auth_headers)).json()
        assert data["tasks"] == []
        assert data["item_ids"] == [series.id, episode.id]
        assert data["file_ids"] == [file.id]
        test_library.enabled = False
        await db_session.commit()
        with activity.track("metadata", item_id=episode.id):
            hidden = (await client.get(url, headers=auth_headers)).json()
            assert not hidden["item_ids"] and not hidden["file_ids"]


async def test_live_titles_link_to_the_played_item_only_for_admins(
    client, db_session, admin_user, admin_auth_headers, auth_headers, test_library
):
    library = test_library.id
    show = MediaItem(kind="series", title="Outlander", metadata_library_id=library)
    movie = MediaItem(kind="movie", title="Coraline", metadata_library_id=library)
    db_session.add_all([show, movie])
    await db_session.flush()
    episode = MediaItem(
        kind="episode",
        title="The Proof",
        series_id=show.id,
        season_number=8,
        episode_number=7,
        metadata_library_id=library,
    )
    db_session.add(episode)
    await db_session.flush()
    for name, item_id in (("film", movie.id), ("episode", episode.id), ("unlinked", None)):
        file = MediaFile(
            file_path=f"{test_library.path}/{name}.mkv", file_name=f"{name}.mkv", file_extension=".mkv", file_size=42
        )
        db_session.add(file)
        await db_session.flush()
        db_session.add(PlaybackSession(id=name, user_id=admin_user.id, media_file_id=file.id, item_id=item_id))
    await db_session.commit()
    url = "/api/v1/activity"
    state = (await client.get(url, headers=admin_auth_headers)).json()
    assert state["stream_count"] == len(state["streams"]) == 3
    streams = {stream["id"]: stream for stream in state["streams"]}
    assert streams["film"]["item_id"] == movie.id and streams["film"]["title"] == "Coraline"
    current = streams["episode"]
    assert current["item_id"] == episode.id
    assert (current["title"], current["season"], current["episodes"], current["episode_title"]) == (
        "Outlander",
        8,
        [7],
        "The Proof",
    )
    assert streams["unlinked"]["title"] == "unlinked" and streams["unlinked"]["item_id"] is None
    dashboard = (await client.get("/api/v1/dashboard/streams", headers=admin_auth_headers)).json()
    assert {row["id"]: row["item_id"] for row in dashboard} == {
        "film": movie.id,
        "episode": episode.id,
        "unlinked": None,
    }
    assert (await client.get(url, headers=auth_headers)).json()["streams"] == []
    test_library.enabled = False
    await db_session.commit()
    hidden = (await client.get(url, headers=admin_auth_headers)).json()
    assert all(stream["item_id"] is None for stream in hidden["streams"])


def test_overlapping_work_cancellation():
    with activity.track("metadata", item_id=11):
        with pytest.raises(asyncio.CancelledError), activity.track("metadata", item_id=11):
            raise asyncio.CancelledError
        assert activity.snapshot(False).item_ids == [11]
    assert activity.snapshot(False).item_ids == []


async def test_activity_socket(db_session, admin_auth_headers, admin_user, monkeypatch):
    monkeypatch.setattr(routes, "async_session_maker", async_sessionmaker(db_session.bind, expire_on_commit=False))
    incoming, outgoing = asyncio.Queue(), asyncio.Queue()

    async def open_socket(token):
        socket = WebSocket({"type": "websocket"}, incoming.get, outgoing.put)
        incoming.put_nowait({"type": "websocket.connect"})
        incoming.put_nowait({"type": "websocket.receive", "text": token})
        task = asyncio.create_task(routes.live_activity(socket))
        assert (await outgoing.get())["type"] == "websocket.accept"
        return task

    async with asyncio.timeout(4):
        invalid = await open_socket("invalid")
        await invalid
        assert (await outgoing.get())["code"] == 4401
        with activity.track("artwork"):
            live = await open_socket(admin_auth_headers["Authorization"].split()[1])
            initial = json.loads((await outgoing.get())["text"])
            assert initial["tasks"][-1]["id"] == "artwork"
        done = json.loads((await outgoing.get())["text"])
        assert done["tasks"] == []
        assert done["revision"] > initial["revision"]
        admin_user.is_active = False
        await db_session.commit()
        activity.catalogue_changed()
        assert (await outgoing.get())["code"] == 4401
        await live


def test_fast_manual_refresh_remains_visible_without_delaying_completion(monkeypatch):
    monkeypatch.setattr(activity, "_manual", {})
    now = 100.0
    monkeypatch.setattr(activity, "monotonic", lambda: now)
    activity.manual_queued(17, 91)
    now += 3
    assert activity.snapshot(False).item_ids == [17]
    before = activity.snapshot(False).revision
    with activity.track("metadata", item_id=17, manual_job=91):
        assert activity.snapshot(True).tasks[-1].id == "metadata"
    finished = activity.snapshot(True)
    assert finished.manual_revision == finished.revision > before
    assert finished.item_ids == [17]
    assert not any(t.id == "metadata" for t in finished.tasks)
    now += 2
    assert activity.snapshot(False).item_ids == []
    with activity.track("metadata", item_id=17, manual_job=92):
        now += 5
        assert activity.snapshot(False).item_ids == [17]
    assert activity.snapshot(False).item_ids == []


def test_newer_manual_refresh_survives_old_job_cleanup(monkeypatch):
    monkeypatch.setattr(activity, "_manual", {})
    activity.manual_queued(3, 10)
    activity.manual_queued(3, 11)
    activity.manual_cancelled(3, 10)
    assert activity.snapshot(False).item_ids == [3]
    activity.manual_cancelled(3, 11)
    assert activity.snapshot(False).item_ids == []


def test_server_build_visible_only_to_admins(monkeypatch):
    from app.services.server_build import server_build

    monkeypatch.setenv("FERELIX_REVISION", "a" * 40)
    monkeypatch.setenv("FERELIX_REF", "refs/heads/main")
    monkeypatch.setenv("FERELIX_REPOSITORY", "owner/server")
    monkeypatch.setattr(activity, "SERVER_BUILD", server_build())
    assert activity.snapshot(True).model_dump()["server_build"] == {
        "revision": "a" * 40,
        "ref": "refs/heads/main",
        "repository": "owner/server",
    }
    assert activity.snapshot(False).server_build is None
