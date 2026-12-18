import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import HTTPException, Request
from pydantic import SecretStr

from app.services import windows_native as windows
from app.services.transcoding.commands import HlsCommandBuilder, HlsCommandOptions
from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice


def request(client="127.0.0.1", host=b"localhost", headers=()):
    return Request({"type": "http", "path": "/", "client": (client, 1234), "headers": [(b"host", host), *headers]})


def test_native_only(monkeypatch):
    monkeypatch.delenv("FERELIX_WINDOWS_DATA", raising=False)
    assert windows.windows_status(request()) is None
    with pytest.raises(HTTPException) as error:
        windows.configure_updates(windows.WindowsSettings())
    assert error.value.status_code == 404


@pytest.mark.parametrize(
    "req",
    [
        request("10.0.0.42"),
        request(host=b"example.org"),
        request(headers=[(b"x-forwarded-for", b"10.0.0.42")]),
        request(headers=[(b"x-forwarded-host", b"example.org")]),
        request(headers=[(b"x-forwarded-proto", b"https")]),
    ],
)
def test_smb_local_only(monkeypatch, tmp_path, req):
    monkeypatch.setattr(windows, "data_root", lambda: tmp_path)
    assert windows.local(request())
    with pytest.raises(HTTPException) as error:
        windows.connect_share(req, windows.Share(path=r"\\nas\movies", username="test", password=SecretStr("password")))
    assert error.value.status_code == 403


@pytest.mark.parametrize("value", [r"C:\Folder", r"\\nas", r"\\?\C:\path", r"\\.\pipe\file", r"\\nas\media\..\film"])
def test_invalid_share(value):
    with pytest.raises(ValueError):
        windows.share_root(value)


def test_only_store_protected_credentials_on_success(monkeypatch, tmp_path):
    share = windows.Share(path=r"\\nas\movies\Action", username="user", password=SecretStr("secret"))
    assert windows.share_root(share.path) == r"\\nas\movies"
    monkeypatch.setattr(windows, "data_root", lambda: tmp_path)
    (tmp_path / "config").mkdir()
    api = Mock()
    api.CryptProtectData.return_value = b"encrypted"
    monkeypatch.setattr(windows, "import_module", lambda _: api)
    monkeypatch.setattr(windows, "Path", lambda _: tmp_path)
    windows.connect(share, False)
    assert not list(tmp_path.rglob("*.smb"))
    windows.connect(share, True)
    assert [p.read_bytes() for p in tmp_path.rglob("*.smb")] == [b"encrypted"]
    api.CryptUnprotectData.return_value = ("Ferelix", api.CryptProtectData.call_args.args[0])
    windows.restore_connections()
    assert api.WNetAddConnection2.call_args.args[1:] == ("secret", "user", 4)


def test_windows_amf_requires_working_encoder(monkeypatch):
    hw = HardwareAcceleration("ffmpeg.exe")
    monkeypatch.setattr("subprocess.run", lambda *a, **kw: SimpleNamespace(stdout="Intel UHD Graphics\nAMD Radeon"))
    monkeypatch.setattr(hw, "_test_encoder", lambda name: name == "h264_amf")
    monkeypatch.setattr(hw, "_test_gpu_decoder", lambda codec, *a, **kw: codec == "h264")
    devices = [HardwareDevice(id="qsv:auto", type="qsv", name="Intel")]
    hw._windows_devices(devices, "hevc_amf", "d3d11va")
    assert len(devices) == 1 and devices[0].integrated
    hw._windows_devices(devices, "h264_amf hevc_amf", "d3d11va")
    amd = devices[1]
    assert amd.encoders == {"h264": "h264_amf"}
    builder = HlsCommandBuilder("ffmpeg.exe", hw)
    options = HlsCommandOptions("in", "out", "pattern", source_video_codec="h264")
    assert builder._should_hardware_decode(amd, options, "h264_amf")
    assert "d3d11va" in builder._hardware_decode_args(amd, True)
    options.source_video_codec = "hevc"
    assert not builder._should_hardware_decode(amd, options, "h264_amf")


@pytest.mark.parametrize("legacy", [{"preview": True}, {"channel": "rolling"}, {"channel": "preview"}])
def test_legacy_update_settings_preserve_automatic_only(tmp_path, monkeypatch, legacy):
    monkeypatch.setattr(windows, "data_root", lambda: tmp_path)
    (tmp_path / "config").mkdir()
    config = tmp_path / "config/updates.json"
    saved = {**legacy, "automatic": False, "request": "old", "install": True}
    config.write_text(json.dumps(saved))
    settings = windows.WindowsSettings.model_validate(saved)
    assert settings.model_dump() == {"automatic": False}
    windows.configure_updates(settings, check=True)
    data = json.loads(config.read_bytes())
    assert data.pop("request") != "old"
    assert data == {"automatic": False, "install": False}


@pytest.mark.parametrize("version", ["1.1.0-beta.1", "0.0.0-rolling.51", "1.1.0"])
def test_cached_update_visibility(tmp_path, monkeypatch, version):
    state = tmp_path / "status.json"
    state.write_text(json.dumps({"status": "available", "available": version, "notes": "release", "request": "old"}))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/updates.json").write_text('{"automatic":false,"channel":"preview","request":"old"}')
    env = {
        "FERELIX_WINDOWS_DATA": str(tmp_path),
        "FERELIX_UPDATE_STATE": str(state),
        "FERELIX_WINDOWS_VERSION": "1.0.0",
    }
    monkeypatch.setattr(windows, "os", SimpleNamespace(name="nt", environ=env, getenv=env.get))
    info = windows.windows_status(request())
    assert info and not info.automatic
    if version == "1.1.0":
        assert info.status == "available" and info.available == version
    else:
        assert info.status == "checking" and info.available is None and info.notes is None
