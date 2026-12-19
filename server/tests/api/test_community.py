from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import AudioTrack, MediaFile, MediaItem, MediaItemFile, PlaybackSession
from app.models.community import MediaIssue
from app.services import community
from app.services.community import now, reconcile, stamp


@pytest.fixture
async def episode(db_session, test_library):
    show = MediaItem(kind="series", title="Show", metadata_library_id=test_library.id)
    file = MediaFile(
        file_name="secret.mkv",
        file_path=f"{test_library.path}/secret.mkv",
        file_extension=".mkv",
        file_identity="1:2",
        file_size=100,
    )
    db_session.add_all([show, file])
    await db_session.flush()
    items = []
    for n in [1, 2]:
        item = MediaItem(
            kind="episode",
            title="Episode",
            season_number=1,
            episode_number=n,
            series_id=show.id,
            metadata_library_id=test_library.id,
        )
        db_session.add(item)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
        items.append(item)
    await db_session.commit()
    return file, show, *items


async def test_reports(client, episode, auth_headers, admin_auth_headers, db_session, test_library):
    file, show, one, two = episode

    async def api(method, path, admin=False, code=200, **body):
        response = await client.request(
            method, "/api/v1/" + path, headers=admin_auth_headers if admin else auth_headers, json=body or None
        )
        assert response.status_code == code, response.text
        return response.json()

    data = {
        "category": "audio",
        "reason": "delay",
        "item_id": one.id,
        "file_id": file.id,
        "position": 10,
        "comment": "test",
        "device": "private-device",
    }
    issue = await api("POST", "issues", **data)
    await api("POST", "issues", code=409, **data)
    assert not (await api("GET", f"items/{two.id}/issues"))["issues"]
    page = f"items/{show.id}/issues"
    result = await api("GET", page)
    assert "private-device" not in str(result) and "secret.mkv" not in str(result)
    assert result["issues"][0]["comments"] == ["test"]
    assert "S01E01" in result["issues"][0]["title"]
    path = f"dashboard/issues/{issue}"
    await api("GET", path, code=403)
    assert (await api("GET", "dashboard/issues", True))["unread"] == 1
    detail = await api("GET", path, True)
    assert "private-device" in str(detail)
    await api("PATCH", path, True, read=detail["attention"], note="internal", reply="public", status="working")
    assert (await api("GET", "dashboard/issues", True))["unread"] == 0
    assert "internal" not in str(await api("GET", page))
    confirm = f"issues/{issue}/confirm"
    await api("POST", confirm, code=429, file_id=file.id)
    await api("POST", confirm, True, file_id=file.id)
    assert (await api("GET", page))["issues"][0]["count"] == 2
    file.file_path += "2"
    await db_session.commit()
    await reconcile(db_session)
    assert (await api("GET", page))["issues"][0]["status"] == "working"
    file.file_size += 1
    await db_session.commit()
    await reconcile(db_session)
    assert (await api("GET", page))["issues"][0]["status"] == "obsolete"
    await api("POST", confirm, file_id=file.id)
    assert (await api("GET", page))["issues"][0]["count"] == 1
    file.file_identity = "1:3"
    await db_session.commit()
    await reconcile(db_session)
    row = await db_session.get(MediaIssue, issue)
    row.obsolete_at = now() - timedelta(days=7)
    await db_session.commit()
    await reconcile(db_session)
    assert not (await api("GET", page))["issues"]
    assert (await api("GET", "users/me/issues"))[0]["status"] == "closed"
    test_library.enabled = False
    await db_session.commit()
    assert not await api("GET", "users/me/issues")


async def test_announcements(client, auth_headers, admin_auth_headers):
    url = "/api/v1/announcements"
    admin = "/api/v1/dashboard/announcements"
    user = (await client.get("/api/v1/users/me", headers=auth_headers)).json()
    body = {
        "kind": "info",
        "title": "test",
        "message": "first",
        "starts": stamp(now()),
        "expires": None,
        "maintenance": None,
        "receipt": True,
        "reminder": False,
        "archived": False,
        "recipients": [user["id"]],
    }
    assert (await client.post(admin, headers=auth_headers, json=body)).status_code == 403
    i = (await client.post(admin, headers=admin_auth_headers, json=body)).json()
    assert not (await client.get(url, headers=admin_auth_headers)).json()
    assert not (await client.get(url, headers=auth_headers)).json()[0]["seen"]
    assert (await client.put(f"{url}/{i}/receipt?revision=1", headers=auth_headers)).status_code == 200
    assert (await client.get(url, headers=auth_headers)).json()[0]["seen"]
    body["message"] = "second"
    await client.post(f"{admin}?notice_id={i}", headers=admin_auth_headers, json=body)
    assert not (await client.get(url, headers=auth_headers)).json()[0]["seen"]
    assert (await client.put(f"{url}/{i}/receipt?revision=1", headers=auth_headers)).status_code == 404


async def test_episode_choices_and_moderation(
    client, episode, auth_headers, admin_auth_headers, test_user, admin_user, db_session
):
    file, show, one, two = episode
    feed = f"/api/v1/items/{show.id}/issues"
    choices = (await client.get(f"/api/v1/items/{show.id}/report-targets", headers=auth_headers)).json()
    assert [row["id"] for row in choices] == [one.id, two.id]
    db_session.add(AudioTrack(media_file_id=file.id, stream_index=3, codec="aac", language="fra"))
    playback = PlaybackSession(
        user_id=test_user.id, item_id=one.id, media_file_id=file.id, play_method="DirectPlay", audio_stream_index=3
    )
    db_session.add(playback)
    await db_session.commit()
    data = {
        "category": "audio",
        "reason": "noise",
        "track": 3,
        "comment": "example",
        "position": 55,
        "session_id": playback.id,
        "file_id": file.id,
        "item_id": one.id,
        "error": "failed /api/v1/video?token=secret_token",
    }
    response = await client.post("/api/v1/issues", json=data, headers=auth_headers)
    assert response.status_code == 200, response.text
    key = response.json()
    path = f"/api/v1/dashboard/issues/{key}"
    result = (await client.get(path, headers=admin_auth_headers)).json()
    report = next(row for row in result["history"] if row["report"])
    assert report["diagnostic"]["audio"]["label"] == "fra · aac"
    assert "secret_token" not in str(report)
    public = (await client.get(feed, headers=auth_headers)).json()
    assert "testuser" not in str(public) and "diagnostic" not in str(public)
    assert public["issues"][0]["position"] == 55
    assert (await client.patch(path, headers=admin_auth_headers, json={"toggle_report": report["report"]})).is_success
    assert "example" not in (await client.get(feed, headers=auth_headers)).text
    assert (await client.patch(path, headers=admin_auth_headers, json={"private": True})).is_success
    assert not (await client.get(feed, headers=auth_headers)).json()["issues"]
    assert (
        await client.post(f"/api/v1/issues/{key}/confirm", json={"file_id": file.id}, headers=auth_headers)
    ).status_code == 404
    assert (
        await client.post("/api/v1/issues", json={**data, "distinct": True}, headers=admin_auth_headers)
    ).status_code == 404


async def test_edition_changes_and_metadata(client, episode, auth_headers, db_session):
    file, _, one, _ = episode

    async def report(category, reason):
        response = await client.post(
            "/api/v1/issues",
            headers=auth_headers,
            json={"file_id": file.id, "item_id": one.id, "category": category, "reason": reason},
        )
        return await db_session.get(MediaIssue, response.json())

    audio = await report("audio", "volume")
    meta = await report("metadata", "poster")

    async def add(name):
        alt = MediaFile(file_name=name, file_path=file.file_path + name, file_size=200, file_extension=".mkv")
        db_session.add(alt)
        await db_session.flush()
        db_session.add(MediaItemFile(media_file_id=alt.id, item_id=one.id))
        await db_session.commit()
        await reconcile(db_session)
        return alt

    await add("alternate")
    assert audio.status == "open"
    file.deleted_at = now()
    await db_session.commit()
    await reconcile(db_session)
    assert audio.status == "open" and audio.ambiguous
    replacement = await add("new")
    assert audio.status == "obsolete" and audio.file_id == replacement.id
    assert meta.status == "open" and meta.file_id == replacement.id
    before = audio.obsolete_at
    await reconcile(db_session)
    assert audio.obsolete_at == before
    response = await client.post(
        f"/api/v1/issues/{audio.id}/verify", headers=auth_headers, json={"file_id": replacement.id, "corrected": True}
    )
    assert response.status_code == 200
    assert audio.obsolete_at == before
    assert (
        await client.post(f"/api/v1/issues/{audio.id}/confirm", headers=auth_headers, json={"file_id": file.id})
    ).status_code == 409


async def test_scheduled_announcement_and_archival(client, auth_headers, admin_auth_headers):
    t = now()
    url = "/api/v1/dashboard/announcements"

    async def active():
        return (await client.get("/api/v1/announcements", headers=auth_headers)).json()

    body = {
        "kind": "maintenance",
        "title": "title",
        "message": "notice",
        "starts": stamp(t + timedelta(days=1)),
        "maintenance": stamp(t + timedelta(days=2)),
        "expires": None,
        "archived": False,
        "receipt": False,
        "reminder": True,
        "recipients": [],
    }
    key = (await client.post(url, headers=admin_auth_headers, json=body)).json()
    assert not await active()
    body["starts"] = stamp(t - timedelta(days=1))
    await client.post(f"{url}?notice_id={key}", headers=admin_auth_headers, json=body)
    assert (await active())[0]["id"] == key
    body["archived"] = True
    await client.post(f"{url}?notice_id={key}", headers=admin_auth_headers, json=body)
    assert not await active()


async def test_monitor_catches_up_at_startup(episode, db_session, client, auth_headers, monkeypatch):
    file, _, one, _ = episode
    key = (
        await client.post(
            "/api/v1/issues",
            headers=auth_headers,
            json={"file_id": file.id, "item_id": one.id, "category": "video", "reason": "black"},
        )
    ).json()
    issue = await db_session.get(MediaIssue, key)
    issue.status = "obsolete"
    issue.obsolete_at = now() - timedelta(days=8)
    await db_session.commit()
    monkeypatch.setattr(community, "async_session_maker", async_sessionmaker(db_session.bind, expire_on_commit=False))
    # End the monitor after its first pass, before querying the shared SQLite connection.
    sleep = AsyncMock(side_effect=StopAsyncIteration)
    monkeypatch.setattr(community, "asyncio", SimpleNamespace(sleep=sleep))
    with pytest.raises(StopAsyncIteration):
        await community.monitor_issues()
    assert await db_session.scalar(select(MediaIssue.status).where(MediaIssue.id == key)) == "closed"
