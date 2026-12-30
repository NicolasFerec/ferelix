import asyncio
import threading
from unittest.mock import AsyncMock, Mock

import pytest

from app import main
from app.models.transcoding import TranscodingJobType
from app.services.playback_session import HlsStartOptions, PlaybackSessionService
from app.services.transcoder import FFmpegTranscoder
from app.services.transcoding import probe_cache
from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice
from app.services.transcoding.hdr import HdrPipeline
from app.services.transcoding.probe_cache import ProbeResults, load_or_probe
from app.services.transcoding.scheduling import Scheduler


def result(name="GPU"):
    return ProbeResults(
        devices=[HardwareDevice("gpu", "nvidia", name, encoders={"h264": "h264_nvenc"}, decoders={"hevc"})],
        hdr=[("gpu", "hevc", "smpte2084", HdrPipeline("cuda", ("-hwaccel", "cuda"), "scale_cuda", "filter", "nv12"))],
        profiles=[("gpu", "hevc", "Main", 8, "scale_cuda")],
        warnings=[],
    )


def test_restart_restores_hdr_and_sdr_and_invalidates_cache(tmp_path, monkeypatch):
    cache = tmp_path / "config/gpu.json"
    monkeypatch.setenv("FERELIX_GPU_CACHE", str(cache))
    key = Mock(return_value="first")
    monkeypatch.setattr(probe_cache, "fingerprint", key)
    measure = Mock(side_effect=lambda _: result())
    monkeypatch.setattr(ProbeResults, "measure", measure)
    load_or_probe("ffmpeg", False)
    scheduler = Scheduler(HardwareAcceleration())
    load_or_probe("ffmpeg", False).apply(scheduler)
    assert scheduler.profiles["gpu", "hevc", "Main", 8] == "scale_cuda"
    assert scheduler.hardware.devices[0].hdr["hevc", "smpte2084"].input_args == ("-hwaccel", "cuda")
    assert scheduler.hardware.devices[0].decoders == {"hevc"}
    measure.assert_called_once()
    key.return_value = "updated"
    load_or_probe("ffmpeg", False)
    assert measure.call_count == 2
    load_or_probe("ffmpeg", True)
    assert measure.call_count == 3
    cache.write_text("{")
    load_or_probe("ffmpeg", False)
    assert measure.call_count == 4


def test_fingerprint_changes_with_gpu_driver_binary_and_tests(tmp_path, monkeypatch):
    for name in ("ffmpeg", "ffprobe"):
        (tmp_path / name).write_bytes(b"binary")
    monkeypatch.setattr(probe_cache.shutil, "which", lambda name: name)
    query = Mock(return_value=b"GPU-1,driver1")
    monkeypatch.setattr(probe_cache, "_query", lambda cmd, *_: query() if cmd == "nvidia-smi" else b"version")
    ffmpeg = str(tmp_path / "ffmpeg")
    keys = [probe_cache.fingerprint(ffmpeg)]
    for info in (b"GPU-2,driver1", b"GPU-2,driver2"):
        query.return_value = info
        keys.append(probe_cache.fingerprint(ffmpeg))
    (tmp_path / "ffmpeg").write_bytes(b"updated")
    keys.append(probe_cache.fingerprint(ffmpeg))
    original = probe_cache.Path.read_bytes
    monkeypatch.setattr(probe_cache.Path, "read_bytes", lambda p: b"new" if p.name == "hdr.py" else original(p))
    keys.append(probe_cache.fingerprint(ffmpeg))
    for key in ("MESA_D3D12_DEFAULT_ADAPTER_NAME", "GALLIUM_DRIVER"):
        monkeypatch.setenv(key, "test-adapter")
        keys.append(probe_cache.fingerprint(ffmpeg))
    assert len(set(keys)) == 7


async def test_probe_is_shared_cancel_safe_and_refresh_keeps_last_snapshot(tmp_path, monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def probe(_, refresh):
        calls.append(refresh)
        entered.set()
        assert release.wait(5)
        return result("new" if refresh else "original")

    monkeypatch.setattr("app.services.transcoder.load_or_probe", probe)
    t = FFmpegTranscoder(str(tmp_path))
    assert calls == []
    task = t.start_detection()
    assert await asyncio.to_thread(entered.wait, 2)
    waiter = asyncio.create_task(t.wait_for_hardware())
    await asyncio.sleep(0)
    waiter.cancel()
    await asyncio.gather(waiter, return_exceptions=True)
    assert not task.done()
    release.set()
    await t.wait_for_hardware()
    entered.clear()
    release.clear()
    refresh = asyncio.create_task(t.hardware_status(refresh=True))
    assert await asyncio.to_thread(entered.wait, 2)
    assert (await t.hardware_status()).devices[0].name == "original"
    release.set()
    assert (await refresh).devices[0].name == "new"
    assert calls == [False, True]


async def test_failed_probe_releases_waiters(tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.transcoder.load_or_probe", Mock(side_effect=RuntimeError()))
    t = FFmpegTranscoder(str(tmp_path))
    await t.wait_for_hardware()
    assert (await t.hardware_status()).warnings
    assert not t.hw_accel.devices


@pytest.mark.parametrize(
    ("job_type", "codec", "mode", "wait"),
    [
        (TranscodingJobType.REMUX, "h264", "auto", False),
        (TranscodingJobType.AUDIO_TRANSCODE, "copy", "auto", False),
        (TranscodingJobType.HLS, "h264", "software", False),
        (TranscodingJobType.HLS, "h264", "auto", True),
    ],
)
async def test_only_video_hardware_requests_wait(job_type, codec, mode, wait, tmp_path, monkeypatch):
    t = FFmpegTranscoder(str(tmp_path))
    monkeypatch.setattr("app.services.playback_session.get_transcoder", lambda: t)
    t.wait_for_hardware = AsyncMock()
    session = AsyncMock()
    session.get.return_value = Mock(hardware_transcoding_device=mode, gpu_policy={})
    service = PlaybackSessionService(session)
    for name in (
        "get_media_file",
        "_claim_playback_intent",
        "_require_current_intent",
        "_stop_previous_jobs",
        "_start_hls_job_locked",
    ):
        monkeypatch.setattr(service, name, AsyncMock())
    await service.start_hls_job(1, HlsStartOptions(job_type, "session", 1, video_codec=codec))
    assert t.wait_for_hardware.await_count == int(wait)


async def test_health_responds_before_gpu_detection_finishes(client, monkeypatch, tmp_path):
    entered = threading.Event()
    release = threading.Event()

    def slow_probe(*_):
        entered.set()
        assert release.wait(5)
        return result()

    monkeypatch.setattr("app.services.transcoder.load_or_probe", slow_probe)
    transcoder = FFmpegTranscoder(str(tmp_path))
    monkeypatch.setattr(main, "get_transcoder", lambda: transcoder)
    for name in ("scheduler", "set_scheduler", "init_job_tracking", "initialize_scheduler_jobs"):
        monkeypatch.setattr(main, name, Mock())
    monkeypatch.setattr(main, "get_or_create_settings", AsyncMock())
    monkeypatch.setattr(main, "cleanup_stalled_jobs_job", AsyncMock(return_value=0))
    monkeypatch.setattr(main, "start_consumers", list)
    monkeypatch.setattr(main, "monitor_libraries", AsyncMock())
    monkeypatch.setattr(main, "monitor_issues", AsyncMock())
    async with main.lifespan(main.app):
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            assert (await client.get("/health")).json() == {"status": "ok"}
            assert not transcoder.hw_accel._detected
        finally:
            release.set()
        await transcoder.wait_for_hardware()
        assert transcoder.hw_accel.devices[0].name == "GPU"
