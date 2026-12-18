from unittest.mock import AsyncMock, MagicMock

from app.models import MediaFile, PlaybackSession, PlaybackSessionStatus, TranscodingJob
from app.models.transcoding import TranscodingJobStatus, TranscodingJobType
from app.services.auth import verify_token
from app.services.devices import stream_signal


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


async def test_browser_qr_is_viewer(client, test_user):
    web = await login(client, "web")
    base = "/api/v1/auth/pairing"
    ticket = (await client.post(base + "/start", json={"name": "Firefox", "device_type": "web"})).json()
    assert (await client.post(base + "/approve", json={"code": ticket["code"]}, headers=bearer(web))).status_code == 204
    grant = (await client.post(base + "/poll", json=ticket)).json()
    assert grant["scope"] == "viewer"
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
