"""Real FFmpeg with simulated device identities."""

import asyncio
import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import Base, MediaFile, PlaybackSession, TranscodingJob, User
from app.models.transcoding import TranscodingJobStatus, TranscodingJobType
from app.services.transcoder import FFmpegTranscoder
from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice
from app.services.transcoding.scheduling import Choice

pytestmark = pytest.mark.skipif(
    os.name != "posix" or not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="POSIX FFmpeg required"
)


@pytest.fixture
async def encoder_db(tmp_path):
    # Background monitors own separate connections. Never share the suite's
    # singleton in-memory connection (and its loop-bound mutex) across tests.
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'gpu.db'}")
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            session.add(User(id=1, username="player", username_normalized="player"))
            await session.commit()
            yield session
    finally:
        await engine.dispose()


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    path = tmp_path_factory.mktemp("source") / "movie.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=320x180:r=24:d=96",
            "-f",
            "lavfi",
            "-i",
            "sine=d=96",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-g",
            "48",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
        timeout=30,
    )
    return path


async def wait_for(check):
    async with asyncio.timeout(15):
        while not check():
            await asyncio.sleep(0.05)


@pytest.mark.parametrize("case", ["success", "generation", "bad_encoder", "startup_failure", "rescue", "late"])
async def test_handoff(encoder_db, monkeypatch, tmp_path, case, video):
    db_session = encoder_db
    media = MediaFile(
        file_path=str(video),
        file_name="movie",
        file_size=1,
        file_extension=".mp4",
        codec="h264",
        duration=96,
        video_tracks=[],
        subtitle_tracks=[],
    )
    db_session.add(media)
    await db_session.flush()
    playback = PlaybackSession(user_id=1, media_file_id=media.id, playback_generation=1)
    db_session.add(playback)
    await db_session.flush()
    row = TranscodingJob(
        id="job", session_id=playback.id, media_file_id=media.id, type=TranscodingJobType.HLS, playback_generation=1
    )
    db_session.add(row)
    await db_session.commit()
    monkeypatch.setattr(
        "app.services.transcoder.async_session_maker", async_sessionmaker(db_session.bind, expire_on_commit=False)
    )
    monkeypatch.setattr(HardwareAcceleration, "detect", lambda self: None)
    monkeypatch.setenv("FERELIX_TRANSCODE_AHEAD_SECONDS", "30")
    t = FFmpegTranscoder(str(tmp_path / "out"), "ffmpeg")
    fake = HardwareDevice("fake", "simulated", "test", encoders={"h264": "missing_encoder"})
    if case == "startup_failure":
        t.hw_accel.devices = [fake]
    if case == "success":
        t.hw_accel.devices = [
            HardwareDevice("av1", "simulated", "gpu1", encoders={"h264": "libx264"}, decoders={"h264", "av1"})
        ]
        t.set_policy({"devices": {"av1": {"sessions": 1}, "basic": {"sessions": 1}}})
    original = t.scheduler.command

    def command(c, o):
        cmd = original(c, o)
        if o.start_time is None:
            # Ubuntu FFmpeg 8.0.1 can stall at 16x before writing the first HLS segment.
            cmd[1:1] = ["-readrate", "8"]
        return cmd

    monkeypatch.setattr(t.scheduler, "command", command)
    try:
        playlist = Path(await t.start_hls_transcode("job", media, session_id=playback.id))
        await wait_for(lambda: t._playback_buffers["job"].paused)
        lease = t.scheduler.jobs["job"]
        if case == "startup_failure":
            assert lease.choice.id == "software" and lease.failures == 1
            return
        old = t._active_jobs["job"]
        prefix = await asyncio.to_thread(playlist.read_text)
        validated = False
        if case in {"rescue", "late"}:
            buffer = t._playback_buffers["job"]
            validate = t._validate_replacement
            # Resume the original encoder with a short reserve. It must keep
            # publishing while the second FFmpeg produces overlapping segments.
            buffer.high_water = 20
            t.update_playback_position(playback.id, buffer.encoded_duration - 13, 1)
            assert not buffer.paused and buffer.ahead_seconds < 20

            async def delay_validation(lease, splice, replacement):
                nonlocal prefix, validated
                assert not buffer.paused
                await wait_for(lambda: buffer.paused)
                advanced = await asyncio.to_thread(playlist.read_text)
                assert advanced.startswith(prefix) and len(advanced) > len(prefix)
                prefix = advanced
                await validate(lease, splice, replacement)
                assert splice.skipped > 0
                validated = True
                if case == "late":
                    buffer.position = splice.boundary - 2

            monkeypatch.setattr(t, "_validate_replacement", delay_validation)
        if case == "generation":
            playback.playback_generation = 2
            await db_session.commit()
        choice = Choice(fake, 1) if case == "bad_encoder" else Choice(reason="overload")
        if case == "success":
            t.hw_accel.devices.append(
                HardwareDevice("basic", "simulated", "gpu2", encoders={"h264": "libx264"}, decoders={"h264"})
            )
            incoming = replace(lease.options, source_video_codec="av1")
            await t._make_room(incoming)
            moved = lease.choice.id == "basic"
            assert t.scheduler.pick(incoming).id == "av1"
            assert t.scheduler.history[0].reason == "scarcity"
        else:
            async with lease.lock:
                moved = await t._replace("job", lease, choice, old, 96)
        assert moved == (case in {"success", "rescue"})
        if not moved:
            if case == "late":
                assert validated
            assert old.returncode is None and t._active_jobs["job"] is old
            assert await asyncio.to_thread(playlist.read_text) == prefix
            assert t.scheduler.history[0].reason == "rollback"
            return
        await old.wait()
        assert t._active_jobs.get("job") is not old
        t.update_playback_position(playback.id, 95, 1)
        await wait_for(lambda: "job" not in t._active_jobs)
        await db_session.refresh(row)
        assert row.status == TranscodingJobStatus.COMPLETED
        assert not t.scheduler.jobs
        data = await asyncio.to_thread(playlist.read_text)
        assert data.startswith(prefix + "#EXT-X-DISCONTINUITY") and "#EXT-X-ENDLIST" in data
        assert "#EXT-X-TARGETDURATION:2" in data and data.count("#EXTINF:2.000000,") == 48
        assert [x for x in data.splitlines() if x.endswith(".ts")] == [f"segment_{i:03d}.ts" for i in range(48)]
        await asyncio.to_thread(
            subprocess.run,
            ["ffmpeg", "-v", "error", "-xerror", "-i", str(playlist), "-f", "null", "-"],
            check=True,
            timeout=20,
        )
    finally:
        if "job" in t._active_jobs:
            await t.stop_job("job")
        for task in list(t._background_tasks):
            task.cancel()
        await asyncio.gather(*t._background_tasks, return_exceptions=True)


@pytest.mark.parametrize("buffered", [True, False])
async def test_speculative_encoder_pauses_and_transfers_to_real_session(
    encoder_db, monkeypatch, tmp_path, video, buffered
):
    from fastapi import Request
    from sqlalchemy import select

    from app.models import Library, Settings
    from app.models.playback import PlayMethod, StreamInfo
    from app.routers.v1.streaming import start_hls_job_response
    from app.services.playback_preload import preparations
    from app.services.playback_session import PlaybackSessionService, hls_options

    db = encoder_db
    file = MediaFile(
        file_path=str(video),
        file_name="movie",
        file_size=video.stat().st_size,
        file_extension=".mp4",
        codec="h264",
        duration=96,
        video_tracks=[],
        subtitle_tracks=[],
        audio_tracks=[],
    )
    db.add_all([file, Library(name="Movies", path=str(video.parent)), Settings(hardware_transcoding_device="software")])
    await db.commit()
    monkeypatch.setattr(
        "app.services.transcoder.async_session_maker", async_sessionmaker(db.bind, expire_on_commit=False)
    )
    encoder = FFmpegTranscoder(str(tmp_path / "out"), "ffmpeg")
    monkeypatch.setattr("app.services.playback_session.get_transcoder", lambda: encoder)
    command = encoder.scheduler.command

    def paced(c, o):
        cmd = command(c, o)
        cmd[1:1] = ["-readrate", "8"]
        return cmd

    monkeypatch.setattr(encoder.scheduler, "command", paced)
    service = PlaybackSessionService(db)
    info = StreamInfo.model_construct(Id=str(file.id), PlayMethod=PlayMethod.TRANSCODE)
    try:
        grant = (
            PlaybackSession(
                id="buffer", user_id=1, device_session_id="device", media_file_id=file.id, media_token_hash="test"
            )
            if buffered
            else None
        )
        await preparations.prepare(service, (1, "device"), "token", file, info, 0, grant)
        assert preparations.pending
        job_id = preparations.pending.job
        await wait_for(lambda: encoder._playback_buffers[job_id].paused)
        process = encoder._active_jobs[job_id]
        assert await db.scalar(select(PlaybackSession.id)) is None
        row = await db.get(TranscodingJob, job_id)
        assert row and row.session_id is None
        playback = PlaybackSession(user_id=1, device_session_id="device", media_file_id=file.id)
        await preparations.leave((1, "device"), "token")
        if buffered:
            await preparations.activate(db, playback, "buffer", None)
            assert playback.id == "buffer" and playback.transcoding_job_id == job_id
        else:
            db.add(playback)
            await db.commit()
            response = await start_hls_job_response(
                file.id, Request({"type": "http", "headers": []}), db, hls_options(info, playback.id, 1, None), "start"
            )
            assert response.id == job_id and response.playlist_ready and response.playback_generation == 1
        await db.refresh(row)
        assert row.session_id == playback.id
        assert encoder._active_jobs[job_id] is process
        assert not encoder._playback_buffers[job_id].paused
        assert preparations.pending is None
    finally:
        if preparations.pending:
            await preparations.discard(preparations.pending.job)
        for job in list(encoder._active_jobs):
            await encoder.stop_job(job)
        for task in list(encoder._background_tasks):
            task.cancel()
        await asyncio.gather(*encoder._background_tasks, return_exceptions=True)
