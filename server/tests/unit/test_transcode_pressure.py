"""Pressure detection and coordination between simultaneous HLS starts and the periodic sweep."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.services.transcoder import FFmpegTranscoder
from app.services.transcoding import pressure


def test_volume_and_memory_thresholds(monkeypatch, tmp_path):
    disk = SimpleNamespace(total=100 * 1024**3, free=3 * 1024**3)
    meminfo = tmp_path / "meminfo"
    monkeypatch.setattr(pressure.shutil, "disk_usage", lambda _: disk)
    monkeypatch.setattr(pressure, "_MEMINFO", meminfo)
    monkeypatch.setattr(pressure, "_CGROUP", tmp_path)
    assert pressure.resource_pressure(tmp_path) is None
    disk.free = 1024**3
    assert pressure.resource_pressure(tmp_path) == "transcode volume"
    disk.total = 4 * 1024**3
    assert pressure.resource_pressure(tmp_path) is None
    meminfo.write_text("MemTotal: 1000000 kB\nMemAvailable: 40000 kB\n")
    assert pressure.resource_pressure(tmp_path) == "system memory"
    meminfo.write_text("MemTotal: 1000000 kB\nMemAvailable: 200000 kB\n")
    (tmp_path / "memory.max").write_text("1000000")
    (tmp_path / "memory.current").write_text("980000")
    assert pressure.resource_pressure(tmp_path) == "container memory"
    (tmp_path / "memory.stat").write_text("inactive_file 300000\n")
    assert pressure.resource_pressure(tmp_path) is None
    (tmp_path / "memory.max").write_text("max")
    assert pressure.resource_pressure(tmp_path) is None


async def test_simultaneous_starts_only_sweep_once_when_low(monkeypatch, tmp_path):
    transcoder = object.__new__(FFmpegTranscoder)
    transcoder.temp_dir = tmp_path
    probe = Mock(return_value=None)
    monkeypatch.setattr("app.services.transcoder.resource_pressure", probe)
    sweep = AsyncMock(return_value=1)
    monkeypatch.setattr(transcoder, "_cleanup_expired_jobs", sweep)
    await transcoder._prepare_job_paths("healthy")
    sweep.assert_not_awaited()
    probe.return_value = "transcode volume"
    await asyncio.gather(transcoder._prepare_job_paths("a"), transcoder._prepare_job_paths("b"))
    assert (tmp_path / "a").exists() and (tmp_path / "b").exists()
    assert await transcoder.cleanup_if_needed() == 0
    sweep.assert_awaited_once()
    # Explicit/manual cleanup still runs during the pressure cooldown.
    assert await transcoder.cleanup_transcode_files() == 1
    assert sweep.await_count == 2
