import json
from unittest.mock import AsyncMock, MagicMock

from fastapi import WebSocket
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import MediaFile, PlaybackSession, PlaybackSessionStatus, TranscodingJob
from app.models.transcoding import TranscodingJobStatus, TranscodingJobType
from app.routers.v1 import activity
from app.services.auth import verify_token
from app.services.devices import revoke_device, stream_signal
from app.services.media_access import issue_media_token


async def login(client, kind):
    result = await client.post(
        "/api/v1/auth/login",
        json={"username": "testuser", "password": "testpassword123", "device_type": kind, "device_id": "test-" + kind},
    )
    assert result.status_code == 200
    return result.json()


def bearer(tokens):
    return {"Authorization": "Bearer " + tokens["access_token"]}


async def test_rotation_and_scoped_revocation(client, test_user, admin_auth_headers, db_session, monkeypatch):
    web = await login(client, "web")
    tv = await login(client, "android_tv")
    payload = verify_token(tv["refresh_token"], "refresh")
    assert payload and "exp" not in payload
    rotated = (await client.post("/api/v1/auth/refresh", json={"refresh_token": tv["refresh_token"]})).json()
    assert rotated["session_id"] == tv["session_id"]
    url = "/api/v1/auth/devices"
    rows = (await client.get(url, headers=bearer(tv))).json()
    assert {row["id"]: row["current"] for row in rows} == {tv["session_id"]: True, web["session_id"]: False}
    assert (await client.delete(url + "/" + web["session_id"], headers=bearer(tv))).status_code == 403
    target = url + "/" + tv["session_id"]
    signal = stream_signal(tv["session_id"])
    await client.delete(target, headers=admin_auth_headers)
    assert not signal.is_set()
    assert (await client.get(url, headers=bearer(tv))).status_code == 200
    media = MediaFile(file_path="/movie.mp4", file_name="movie", file_size=1, file_extension=".mp4")
    db_session.add(media)
    await db_session.flush()
    playback = PlaybackSession(user_id=test_user.id, media_file_id=media.id, device_session_id=tv["session_id"])
    db_session.add(playback)
    await db_session.flush()
    db_session.add(
        TranscodingJob(
            id="tv",
            session_id=playback.id,
            media_file_id=media.id,
            type=TranscodingJobType.HLS,
            status=TranscodingJobStatus.RUNNING,
        )
    )
    await db_session.commit()
    encoder = MagicMock()
    encoder.stop_job = AsyncMock(return_value=True)
    monkeypatch.setattr("app.services.devices.get_transcoder", lambda: encoder)
    assert (await client.delete(target, headers=bearer(web))).status_code == 204
    encoder.stop_job.assert_awaited_once_with("tv")
    assert signal.is_set()
    await db_session.refresh(playback)
    assert playback.status == PlaybackSessionStatus.ENDED
    for grant in [tv, rotated]:
        assert (await client.get(url, headers=bearer(grant))).status_code == 401
    assert (
        await client.post("/api/v1/auth/refresh", json={"refresh_token": rotated["refresh_token"]})
    ).status_code == 401
    assert len((await client.get(url, headers=bearer(web))).json()) == 1


async def test_browser_qr_is_viewer(client, test_user, db_session, monkeypatch):
    web = await login(client, "web")
    base = "/api/v1/auth/pairing"
    ticket = (await client.post(base + "/start", json={"name": "Firefox", "device_type": "web"})).json()
    assert (await client.post(base + "/approve", json={"code": ticket["code"]}, headers=bearer(web))).status_code == 204
    grant = (await client.post(base + "/poll", json=ticket)).json()
    assert grant["scope"] == "viewer"
    monkeypatch.setattr(activity, "async_session_maker", async_sessionmaker(db_session.bind, expire_on_commit=False))
    receive = AsyncMock(
        side_effect=[
            {"type": "websocket.connect"},
            {"type": "websocket.receive", "text": grant["access_token"]},
            {"type": "websocket.disconnect", "code": 1000},
        ]
    )
    send = AsyncMock()
    await activity.live_activity(WebSocket({"type": "websocket"}, receive, send))
    frame = send.await_args_list[1].args[0]
    assert frame["type"] == "websocket.send"
    assert json.loads(frame["text"])["tasks"] == []
    for path in ["users/me/watchlist", "users/me/followed", "activity"]:
        assert (await client.get("/api/v1/" + path, headers=bearer(grant))).status_code == 200
    assert (await client.get("/api/v1/users/me", headers=bearer(grant))).status_code == 403
    assert (
        await client.request(
            "DELETE",
            "/api/v1/auth/devices/" + web["session_id"],
            headers=bearer(grant),
            json={"password": "testpassword123"},
        )
    ).status_code == 204


async def test_revoke_during_first_directplay_file_lookup(client, test_user, db_session, monkeypatch, tmp_path):
    grant = await login(client, "web")
    path = tmp_path / "movie.mp4"
    path.write_bytes(b"video")
    media = MediaFile(file_path=str(path), file_name="movie", file_size=5, file_extension=".mp4")
    db_session.add(media)
    await db_session.flush()
    token, digest = issue_media_token()
    playback = PlaybackSession(
        user_id=test_user.id, media_file_id=media.id, device_session_id=grant["session_id"], media_token_hash=digest
    )
    db_session.add(playback)
    await db_session.commit()
    get = db_session.get

    async def revoke_before_lookup(model, *args, **kwargs):
        if model is MediaFile:
            await revoke_device(db_session, test_user.id, grant["session_id"])
        return await get(model, *args, **kwargs)

    monkeypatch.setattr(db_session, "get", revoke_before_lookup)
    response = await client.get(f"/api/v1/stream/{media.id}", params={"session_id": playback.id, "media_token": token})
    assert response.status_code == 401
    assert b"video" not in response.content


async def test_phone_login_is_viewer_and_identified(client, test_user):
    tokens = await login(client, "android")
    assert tokens["scope"] == "viewer"
    devices = (await client.get("/api/v1/auth/devices", headers=bearer(tokens))).json()
    assert any(row["current"] and row["device_type"] == "android" for row in devices)


async def test_phone_browser_approval(client, test_user):
    web = await login(client, "web")
    base = "/api/v1/auth/pairing"
    ticket = (await client.post(base + "/start", json={"name": "Pixel", "device_type": "android"})).json()
    body = {"code": ticket["code"]}
    preview = await client.post(base + "/preview", json=body, headers=bearer(web))
    assert preview.json()["device_type"] == "android"
    assert (await client.post(base + "/approve", json=body, headers=bearer(web))).status_code == 204
    grant = (await client.post(base + "/poll", json=ticket)).json()
    assert grant["scope"] == "viewer"
    assert (await client.get("/api/v1/users/me", headers=bearer(grant))).status_code == 403


async def test_tizen_pairing_and_revocation(client, test_user):
    web = bearer(await login(client, "web"))
    tv = await login(client, "tizen")
    assert tv["scope"] == "viewer"
    base = "/api/v1/auth/pairing"
    ticket = (await client.post(base + "/start", json={"name": "Salon", "device_type": "tizen"})).json()
    code = {"code": ticket["code"]}
    assert (await client.post(base + "/preview", json=code, headers=web)).json()["device_type"] == "tizen"
    assert (await client.post(base + "/approve", json=code, headers=web)).status_code == 204
    grant = (await client.post(base + "/poll", json=ticket)).json()
    assert grant["scope"] == "viewer"
    url = "/api/v1/auth/tv/devices"
    rows = (await client.get(url, headers=web)).json()
    assert {row["name"] for row in rows} == {"Salon", "Samsung TV"}
    assert (await client.delete(url + "/" + grant["session_id"], headers=web)).status_code == 204
    assert (await client.get("/api/v1/auth/devices", headers=bearer(grant))).status_code == 401
