"""Only temporary directories and simulated device metadata are used."""

from unittest.mock import Mock

import pytest

from app.services import storage_health as storage


@pytest.fixture(autouse=True)
def reset(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "_samples", {})
    monkeypatch.setattr(
        storage, "locations", lambda _: {"server": tmp_path, "metadata": tmp_path / "new", "transcode": tmp_path}
    )
    monkeypatch.setattr(storage, "medium", lambda *_: "unknown")


def test_capacity_deduplicates_and_is_read_only(monkeypatch, tmp_path):
    probe = Mock(return_value=78)
    monkeypatch.setattr(storage, "sample", probe)
    (volume,) = storage.storage_health(tmp_path)
    assert volume.free and volume.total and volume.total >= volume.free
    assert volume.locations["metadata"] == str(tmp_path / "new")
    assert volume.iops is None and not volume.slow
    probe.assert_not_called()
    for _ in range(2):
        (volume,) = storage.storage_health(tmp_path, run=True)
        assert volume.iops == 78 and volume.slow and volume.medium == "unknown"
    probe.assert_called_once_with(tmp_path)
    assert not list(tmp_path.iterdir())


def test_separate_cache_volume(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "existing_folder", lambda path: (path, 2 if path.name == "new" else 1))
    monkeypatch.setattr(storage, "medium", lambda _, dev: "rotating" if dev == 2 else "solid")
    monkeypatch.setattr(storage, "sample", lambda _: 500)
    (tmp_path / "new").mkdir()
    server, cache = storage.storage_health(tmp_path, run=True)
    assert "server" in server.locations and not server.slow
    assert "metadata" in cache.locations and cache.slow


def test_temporary_file_removed_even_on_failure(monkeypatch, tmp_path):
    sync = Mock()
    monkeypatch.setattr(storage.os, "fsync", sync)
    assert storage.sample(tmp_path) > 0 and sync.call_count == 32
    assert not list(tmp_path.iterdir())
    sync.side_effect = OSError()
    (volume,) = storage.storage_health(tmp_path, run=True)
    assert volume.free and volume.iops is None and not list(tmp_path.iterdir())


def test_skip_full_volume(monkeypatch, tmp_path):
    monkeypatch.setattr(storage.shutil, "disk_usage", lambda _: Mock(free=100, total=1000))
    monkeypatch.setattr(storage, "sample", Mock(side_effect=AssertionError))
    (volume,) = storage.storage_health(tmp_path, run=True)
    assert volume.free == 100 and volume.iops is None


async def test_storage_admin_only(client, auth_headers, admin_auth_headers, monkeypatch, tmp_path):
    from app.routers.v1 import dashboard

    monkeypatch.setattr(dashboard, "get_transcoder", lambda: Mock(temp_dir=tmp_path))
    monkeypatch.setattr(storage, "sample", lambda _: 225)
    path = "/api/v1/dashboard/storage"
    for method, suffix in [(client.get, ""), (client.post, "/measure")]:
        assert (await method(path + suffix, headers=auth_headers)).status_code == 403
    assert (await client.get(path, headers=admin_auth_headers)).json()[0]["iops"] is None
    assert (await client.post(path + "/measure", headers=admin_auth_headers)).json()[0]["iops"] == 225
