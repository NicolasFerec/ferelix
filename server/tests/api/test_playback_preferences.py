"""Persisted playback preferences cross the API, negotiation and encoder-start boundary."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models import AudioTrack, MediaFile, PlaybackSession, SubtitleTrack, TranscodingJob, VideoTrack
from app.models.transcoding import TranscodingJobStatus, TranscodingJobType
from app.services.transcoder import FFmpegTranscoder
from tests.unit.test_stream_builder import create_device_profile


@pytest.fixture
async def preference_media(db_session, tmp_path):
    source = tmp_path / "film.mp4"
    source.touch()
    media = MediaFile(file_path=str(source), file_name=source.name, file_size=0, file_extension=".mp4")
    media.video_tracks = [VideoTrack(stream_index=0, codec="h264", is_default=True)]
    media.audio_tracks = [
        AudioTrack(stream_index=1, codec="aac", language="fra", is_default=True),
        AudioTrack(stream_index=2, codec="aac", language="eng", is_default=False),
    ]
    media.subtitle_tracks = [
        SubtitleTrack(stream_index=3, codec="hdmv_pgs_subtitle", language="fre", is_forced=True, is_default=False),
        SubtitleTrack(stream_index=4, codec="subrip", language="eng", is_forced=False, is_default=True),
    ]
    db_session.add(media)
    await db_session.commit()
    return media


def profile_request(**overrides):
    return {"DeviceProfile": create_device_profile().model_dump(), **overrides}


async def test_preferences_persist_without_changing_active_playback(
    client, db_session, test_user, auth_headers, preference_media, monkeypatch
):
    playback = PlaybackSession(user_id=test_user.id, media_file_id=preference_media.id, playback_generation=3)
    db_session.add(playback)
    await db_session.flush()
    job = TranscodingJob(
        media_file_id=preference_media.id,
        session_id=playback.id,
        playback_generation=3,
        type=TranscodingJobType.HLS,
        status=TranscodingJobStatus.RUNNING,
    )
    db_session.add(job)
    await db_session.commit()
    transcoder = MagicMock()
    monkeypatch.setattr("app.services.playback_session.get_transcoder", lambda: transcoder)
    response = await client.patch(
        "/api/v1/users/me",
        headers=auth_headers,
        json={
            "preferred_audio_language": " EN ",
            "preferred_subtitle_language": "FR_ca",
            "prefer_sdh": True,
            "subtitle_mode": "forced",
        },
    )
    assert response.status_code == 200
    assert response.json()["preferred_audio_language"] == "en"
    assert response.json()["preferred_subtitle_language"] == "fr-ca"
    current = (await client.get("/api/v1/users/me", headers=auth_headers)).json()
    assert current["subtitle_mode"] == "forced"
    assert current["prefer_sdh"] is True
    await db_session.refresh(playback)
    await db_session.refresh(job)
    assert playback.playback_generation == 3
    assert job.status == TranscodingJobStatus.RUNNING
    assert transcoder.mock_calls == []
    response = await client.patch("/api/v1/users/me", headers=auth_headers, json={"preferred_audio_language": None})
    assert response.json()["preferred_audio_language"] is None
    assert response.json()["preferred_subtitle_language"] == "fr-ca"


@pytest.mark.parametrize(
    "payload",
    [
        {"preferred_audio_language": "French"},
        {"preferred_subtitle_language": "a"},
        {"subtitle_mode": "sometimes"},
    ],
)
async def test_invalid_preference_is_rejected(client, auth_headers, payload):
    response = await client.patch("/api/v1/users/me", headers=auth_headers, json=payload)
    assert response.status_code == 422


async def test_automatic_nondefault_audio_is_remuxed_and_explicit_index_wins(
    client, db_session, test_user, auth_headers, preference_media
):
    test_user.preferred_audio_language = "en"
    await db_session.commit()
    endpoint = f"/api/v1/playback-info/{preference_media.id}"
    response = await client.post(endpoint, headers=auth_headers, json=profile_request())
    assert response.status_code == 200
    info = response.json()["MediaSources"][0]
    assert info["AudioStreamIndex"] == 2
    assert info["PlayMethod"] == "DirectStream"
    assert info["SubtitleStreamIndex"] is None
    response = await client.post(endpoint, headers=auth_headers, json=profile_request(AudioStreamIndex=1))
    assert response.json()["MediaSources"][0]["AudioStreamIndex"] == 1
    assert response.json()["MediaSources"][0]["PlayMethod"] == "DirectPlay"


async def test_preferred_image_subtitle_is_sent_to_the_real_startup_service_for_burning(
    client, db_session, test_user, auth_headers, preference_media, monkeypatch, tmp_path
):
    test_user.preferred_audio_language = "en"
    test_user.preferred_subtitle_language = "fr"
    test_user.subtitle_mode = "forced"
    playback = PlaybackSession(user_id=test_user.id, media_file_id=preference_media.id)
    db_session.add(playback)
    await db_session.commit()
    transcoder = FFmpegTranscoder(temp_dir=str(tmp_path / "transcodes"))
    transcoder.hw_accel.selected_device = "software"
    transcoder.hw_accel._detected = True
    transcoder.set_hardware_device = MagicMock()
    transcoder._mark_job_running = AsyncMock()
    transcoder._launch_ffmpeg = AsyncMock(return_value="playlist.m3u8")
    monkeypatch.setattr("app.services.playback_session.get_transcoder", lambda: transcoder)
    response = await client.post(
        f"/api/v1/start-stream/{preference_media.id}",
        headers=auth_headers,
        json=profile_request(PlaybackSessionId=playback.id, PlaybackGeneration=1),
    )
    assert response.status_code == 200
    assert response.json()["method"] == "hls_transcode"
    assert response.json()["subtitle_stream_index"] == "3"
    assert response.json()["subtitle_delivery_method"] == "Encode"
    command = transcoder._launch_ffmpeg.call_args.args[2]
    assert "[0:0][0:3]overlay" in command[command.index("-filter_complex") + 1]
    assert "0:2" in command
    assert command[command.index("-c:v") + 1] == "libx264"


async def test_explicit_subtitle_off_and_text_override_persisted_forced_mode(
    client, db_session, test_user, auth_headers, preference_media
):
    test_user.subtitle_mode = "forced"
    test_user.preferred_subtitle_language = "fr"
    await db_session.commit()
    endpoint = f"/api/v1/playback-info/{preference_media.id}"
    response = await client.post(endpoint, headers=auth_headers, json=profile_request(SubtitleStreamIndex=-1))
    info = response.json()["MediaSources"][0]
    assert info["SubtitleStreamIndex"] is None
    assert info["PlayMethod"] == "DirectPlay"
    response = await client.post(endpoint, headers=auth_headers, json=profile_request(SubtitleStreamIndex=4))
    info = response.json()["MediaSources"][0]
    assert info["SubtitleStreamIndex"] == 4
    assert info["SubtitleDeliveryMethod"] == "External"
    assert info["SubtitleUrl"] == f"/api/v1/subtitle/{preference_media.id}/4"
    assert info["PlayMethod"] == "DirectPlay"


async def test_file_details_expose_resolved_track_preferences(
    client, db_session, test_user, auth_headers, preference_media
):
    test_user.preferred_audio_language = "en"
    test_user.preferred_subtitle_language = "fr"
    test_user.subtitle_mode = "forced"
    await db_session.commit()
    endpoint = f"/api/v1/media/{preference_media.id}"
    response = await client.get(endpoint, headers=auth_headers)
    assert response.status_code == 200
    details = response.json()
    assert details["default_video_stream_index"] == 0
    assert details["default_audio_stream_index"] == 2
    assert details["default_subtitle_stream_index"] == 3
    test_user.subtitle_mode = "off"
    await db_session.commit()
    assert (await client.get(endpoint, headers=auth_headers)).json()["default_subtitle_stream_index"] is None


async def test_mistagged_english_track_matches_detail_and_playback_without_rescan(
    client, db_session, test_user, auth_headers, preference_media
):
    french, english = preference_media.audio_tracks
    french.language = english.language = "fre"
    french.title = "Français VFF AC3 5.1"
    english.title = "English DTS 5.1"
    test_user.preferred_audio_language = "en"
    await db_session.commit()
    detail = (await client.get(f"/api/v1/media/{preference_media.id}", headers=auth_headers)).json()
    assert detail["default_audio_stream_index"] == 2
    tracks = {track["stream_index"]: track for track in detail["audio_tracks"]}
    assert tracks[1]["effective_language"] == "fr"
    assert tracks[1]["display_title"] == "VFF AC3 5.1"
    assert tracks[2]["effective_language"] == "en"
    assert tracks[2]["language"] == "fre"
    assert tracks[2]["display_title"] == "DTS 5.1"
    path = f"/api/v1/playback-info/{preference_media.id}"
    response = await client.post(path, headers=auth_headers, json=profile_request())
    source = response.json()["MediaSources"][0]
    assert source["AudioStreamIndex"] == 2
    assert next(stream["Language"] for stream in source["MediaStreams"] if stream["Index"] == 2) == "en"
    explicit = await client.post(path, headers=auth_headers, json=profile_request(AudioStreamIndex=1))
    assert explicit.json()["MediaSources"][0]["AudioStreamIndex"] == 1


async def test_title_forced_and_language_exposed_in_detail_and_playback(
    client, db_session, test_user, auth_headers, preference_media
):
    test_user.preferred_subtitle_language = "fr-ca"
    test_user.subtitle_mode = "forced"
    preference_media.subtitle_tracks[1].title = "Français VFQ forced"
    await db_session.commit()
    data = (await client.get(f"/api/v1/media/{preference_media.id}", headers=auth_headers)).json()
    assert data["default_subtitle_stream_index"] == 4
    track = next(t for t in data["subtitle_tracks"] if t["stream_index"] == 4)
    assert track["presentation"]["forced"] and track["presentation"]["language"] == "fr-CA"
    response = await client.post(
        f"/api/v1/playback-info/{preference_media.id}", headers=auth_headers, json=profile_request()
    )
    source = response.json()["MediaSources"][0]
    assert source["SubtitleStreamIndex"] == 4
    assert source["SubtitleDeliveryMethod"] == "External"
    stream = next(s for s in source["MediaStreams"] if s["Index"] == 4)
    assert stream["Language"] == "fr-CA" and stream["IsForced"]


@pytest.mark.parametrize("device", ["web", "android", "android_tv"])
async def test_preload_respects_mode_visibility_and_history(
    device, client, db_session, test_user, test_library, preference_media, monkeypatch
):
    from sqlalchemy import select

    from app.models import Settings

    login = await client.post(
        "/api/v1/auth/login",
        json={
            "username": test_user.username,
            "password": "testpassword123",
            "device_type": device,
            "device_id": "test-" + device,
        },
    )
    if device != "web":
        assert login.json()["scope"] == "viewer"
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    url = f"/api/v1/prepare-playback/{preference_media.id}?token=test"
    read = MagicMock()
    monkeypatch.setattr("app.services.playback_preload.read_start", read)
    settings = Settings(playback_preload="off")
    db_session.add(settings)
    await db_session.commit()

    async def prepare():
        return (await client.post(url, headers=headers, json=profile_request(StartTimeSeconds=37))).status_code

    assert await prepare() == 204
    read.assert_not_called()
    settings.playback_preload = "read"
    await db_session.commit()
    assert await prepare() == 404
    test_library.path = str(Path(preference_media.file_path).parent)
    await db_session.commit()
    assert await prepare() == 204
    assert read.call_args.args[1] == 37
    assert (await client.delete("/api/v1/prepare-playback?token=test", headers=headers)).status_code == 204
    assert await db_session.scalar(select(PlaybackSession.id)) is None
    assert await db_session.scalar(select(TranscodingJob.id)) is None


async def test_buffered_direct_play_promotes_once(client, db_session, test_user, test_library, preference_media):
    from sqlalchemy import select

    from app.services.playback_preload import preparations

    path = Path(preference_media.file_path)
    import asyncio

    preference_media.file_size = await asyncio.to_thread(path.write_bytes, b"synthetic")
    test_library.path = str(path.parent)
    await db_session.commit()
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "username": test_user.username,
            "password": "testpassword123",
            "device_type": "web",
            "device_id": "buffer",
        },
    )
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    mid = preference_media.id
    try:
        response = await client.post(
            f"/api/v1/prepare-playback/{mid}?token=test&buffer=true",
            headers=headers,
            json=profile_request(SubtitleStreamIndex=-1, AudioStreamIndex=1),
        )
        assert response.status_code == 200, response.text
        grant = response.json()
        assert grant["job_id"] is None
        assert await db_session.scalar(select(PlaybackSession.id)) is None
        params = {"session_id": grant["id"], "media_token": grant["media_access_token"]}
        url = f"/api/v1/stream/{mid}"
        assert (await client.get(url, params={**params, "media_token": "wrong"})).status_code == 401
        assert (await client.get(url + "0", params=params)).status_code == 404
        assert (await client.get(url, params=params, headers={"Range": "bytes=0-2"})).content == b"syn"
        assert await db_session.scalar(select(PlaybackSession.id)) is None
        payload = {"media_file_id": mid, "prepared_session_id": grant["id"]}
        response = await client.post("/api/v1/playback-sessions", headers=headers, json=payload)
        assert response.is_success, response.text
        assert response.json()["id"] == grant["id"]
        assert response.json()["playback_generation"] == 1
        assert (await client.get(url, params=params)).content == b"synthetic"
        assert (await client.post("/api/v1/playback-sessions", headers=headers, json=payload)).status_code == 409
    finally:
        await preparations.stop()
