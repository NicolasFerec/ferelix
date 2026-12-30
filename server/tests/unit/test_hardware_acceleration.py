"""Tests for hardware transcoding detection and selection."""

from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired

import pytest

from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice
from app.services.transcoding.hdr import probe_hdr


def test_software_selection_uses_software_encoder() -> None:
    hw_accel = HardwareAcceleration(selected_device="software")
    hw_accel.devices = [
        HardwareDevice(
            id="nvidia:0",
            type="nvidia",
            name="NVIDIA GPU",
            index=0,
            encoders={"h264": "h264_nvenc"},
        )
    ]
    hw_accel._detected = True

    encoder, args = hw_accel.get_video_encoder("h264")

    assert encoder == "libx264"
    assert "-preset" in args


def test_auto_selection_uses_first_available_hardware_device() -> None:
    hw_accel = HardwareAcceleration(selected_device="auto")
    hw_accel.devices = [
        HardwareDevice(
            id="vaapi:/dev/dri/renderD128",
            type="vaapi",
            name="VAAPI renderD128",
            path="/dev/dri/renderD128",
            encoders={"h264": "h264_vaapi"},
        )
    ]
    hw_accel._detected = True

    encoder, args = hw_accel.get_video_encoder("h264")

    assert encoder == "h264_vaapi"
    assert args == []


def test_selected_nvidia_device_adds_gpu_encoder_arg() -> None:
    hw_accel = HardwareAcceleration(selected_device="nvidia:1")
    hw_accel.devices = [
        HardwareDevice(
            id="nvidia:1",
            type="nvidia",
            name="NVIDIA GPU",
            index=1,
            encoders={"hevc": "hevc_nvenc"},
        )
    ]
    hw_accel._detected = True

    encoder, args = hw_accel.get_video_encoder("hevc")

    assert encoder == "hevc_nvenc"
    assert args[-2:] == ["-gpu", "1"]


def test_nvidia_device_name_identifies_nvenc_nvdec_backend() -> None:
    hw_accel = HardwareAcceleration()

    assert hw_accel._nvidia_device_name("NVIDIA GeForce GTX 1060 6GB") == "NVENC/NVDEC - GeForce GTX 1060 6GB"


def test_status_warns_when_selected_device_is_not_detected() -> None:
    hw_accel = HardwareAcceleration(selected_device="vaapi:/dev/dri/renderD129")
    hw_accel.devices = []
    hw_accel._detected = True

    status = hw_accel.status()

    assert status.active_device_id is None
    assert "was not detected" in status.warnings[0]


def test_ffmpeg_vaapi_decoders_probe_h264_and_hevc(monkeypatch, tmp_path) -> None:
    def fake_run(cmd, **kwargs):
        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        output = cmd[-1]
        if isinstance(output, str) and output.endswith((".h264", ".hevc")):
            (tmp_path / output.split("/")[-1]).write_bytes(b"sample")
        return Result()

    monkeypatch.setattr("app.services.transcoding.hardware.subprocess.run", fake_run)
    hw_accel = HardwareAcceleration()

    decoders = hw_accel._ffmpeg_vaapi_decoders(
        tmp_path / "renderD128",
        encoders_output="libx264 libx265",
        hwaccels_output="vaapi",
    )

    assert decoders == {"h264", "hevc"}


def test_vaapi_probe_rejects_successful_software_fallback(monkeypatch, tmp_path) -> None:
    def fake_run(cmd, **kwargs):
        # A software-only decoder succeeds with the null muxer but cannot
        # supply a hardware frame to hwdownload.
        class Result:
            returncode = int("-hwaccel" in cmd and "hwdownload,format=nv12" in cmd)

        return Result()

    monkeypatch.setattr("app.services.transcoding.hardware.subprocess.run", fake_run)
    assert (
        HardwareAcceleration()._ffmpeg_vaapi_decoders(
            tmp_path / "renderD128", encoders_output="libx264 libx265", hwaccels_output="vaapi"
        )
        == set()
    )


def test_vaapi_device_name_uses_lspci_chip_name(monkeypatch) -> None:
    class Result:
        returncode = 0
        stdout = "c3:00.0 VGA compatible controller: Advanced Micro Devices, Inc. [AMD/ATI] Navi 23 [Radeon RX 6600]\n"
        stderr = ""

    monkeypatch.setattr("app.services.transcoding.hardware.subprocess.run", lambda *args, **kwargs: Result())

    hw_accel = HardwareAcceleration()
    monkeypatch.setattr(hw_accel, "_vaapi_pci_slot", lambda render_device: "0000:c3:00.0")

    assert hw_accel._vaapi_device_name(Path("/dev/dri/renderD128")) == "VAAPI - Radeon RX 6600"


def test_unavailable_nvidia_vaapi_render_device_is_hidden(monkeypatch, tmp_path) -> None:
    render_device = tmp_path / "renderD128"
    render_device.touch()

    hw_accel = HardwareAcceleration()
    monkeypatch.setattr("app.services.transcoding.hardware.Path.glob", lambda self, pattern: [render_device])
    monkeypatch.setattr(hw_accel, "_test_vaapi_encoder", lambda *args, **kwargs: False)
    monkeypatch.setattr(hw_accel, "_vainfo", lambda render_device: (set(), None))
    monkeypatch.setattr(hw_accel, "_ffmpeg_vaapi_decoders", lambda *args, **kwargs: set())
    monkeypatch.setattr(hw_accel, "_vaapi_vendor_id", lambda render_device: "0x10de")

    devices = hw_accel._detect_vaapi_devices(
        encoders_output="h264_vaapi",
        hwaccels_output="vaapi",
    )

    assert devices == []


def test_pci_device_name_is_trimmed_for_readability() -> None:
    hw_accel = HardwareAcceleration()

    assert hw_accel._clean_pci_device_name("Advanced Micro Devices, Inc. [AMD/ATI] HawkPoint1 (rev d3)") == (
        "HawkPoint1"
    )
    assert hw_accel._clean_pci_device_name("Intel Corporation Alder Lake-P GT2 [Iris Xe Graphics]") == (
        "Iris Xe Graphics"
    )
    assert hw_accel._clean_pci_device_name("NVIDIA Corporation GA104 [GeForce RTX 3070] (rev a1)") == (
        "GeForce RTX 3070"
    )


def test_nvidia_decoders_are_probed_before_being_reported(monkeypatch, tmp_path) -> None:
    calls: list[list[str]] = []

    class FakeTemporaryDirectory:
        def __enter__(self):
            return tmp_path

        def __exit__(self, *args) -> None:
            return None

    def fake_run(cmd, **kwargs):
        calls.append(cmd)

        class Result:
            stdout = ""
            stderr = ""

            def __init__(self, returncode: int):
                self.returncode = returncode

        output = cmd[-1]
        if isinstance(output, str) and output.endswith(".mkv"):
            (tmp_path / output.split("/")[-1]).write_bytes(b"sample")
            return Result(0)

        if "av1_cuvid" in cmd:
            return Result(1)

        return Result(0)

    monkeypatch.setattr("app.services.transcoding.hardware.tempfile.TemporaryDirectory", FakeTemporaryDirectory)
    monkeypatch.setattr("app.services.transcoding.hardware.subprocess.run", fake_run)

    hw_accel = HardwareAcceleration()
    device = HardwareDevice(
        id="nvidia:0",
        type="nvidia",
        name="NVIDIA GPU",
        index=0,
    )

    hw_accel._populate_nvidia_device(
        device,
        encoders_output="h264_nvenc libx264 av1_nvenc libaom-av1",
        decoders_output="h264_cuvid av1_cuvid",
        index=0,
    )

    assert device.decoders == {"h264"}
    assert any("av1_cuvid" in call for call in calls)


def test_nvidia_hevc_decode_probe_uses_realistic_sample(monkeypatch, tmp_path) -> None:
    calls: list[list[str]] = []

    class FakeTemporaryDirectory:
        def __enter__(self):
            return tmp_path

        def __exit__(self, *args) -> None:
            return None

    def fake_run(cmd, **kwargs):
        calls.append(cmd)

        class Result:
            returncode = 0
            stdout = b""
            stderr = b""

        output = cmd[-1]
        if isinstance(output, str) and output.endswith(".mkv"):
            (tmp_path / output.split("/")[-1]).write_bytes(b"sample")
        return Result()

    monkeypatch.setattr("app.services.transcoding.hardware.tempfile.TemporaryDirectory", FakeTemporaryDirectory)
    monkeypatch.setattr("app.services.transcoding.hardware.subprocess.run", fake_run)

    hw_accel = HardwareAcceleration()

    assert hw_accel._test_gpu_decoder(
        "hevc",
        "hevc_cuvid",
        "libx265 hevc_cuvid",
        index=0,
    )

    encode_cmd = calls[0]
    assert "color=black:s=256x256:d=0.2" in encode_cmd
    assert encode_cmd[encode_cmd.index("-frames:v") + 1] == "3"
    assert encode_cmd[encode_cmd.index("-pix_fmt") + 1] == "yuv420p"


@pytest.mark.parametrize("failures, expected", [(0, "cuda"), (1, "cuda-opencl"), (2, "cuda-cpu"), (3, None)])
def test_nvidia_hdr_probe_requires_encoded_frames(monkeypatch, failures, expected):
    calls = []

    def fake_run(cmd, **kwargs):
        if "libx265" in cmd:
            assert "yuv420p10le" in cmd
            return CompletedProcess(cmd, 0, stdout=b"sample")
        assert kwargs["input"] == b"sample"
        assert cmd[cmd.index("-hwaccel_device") + 1] == cmd[cmd.index("-gpu") + 1] == "1"
        vf = cmd[cmd.index("-vf") + 1]
        assert vf.startswith("scale_cuda=")
        calls.append(vf)
        if "tonemap_cuda" in vf and failures >= 1:
            raise TimeoutError
        if "tonemap_opencl" in vf and failures >= 2:
            return CompletedProcess(cmd, 1, stderr=b"OpenCL unavailable")
        return CompletedProcess(cmd, 0, stdout=b"" if failures == 3 else b"frame", stderr=b"")

    monkeypatch.setattr("app.services.transcoding.hdr.subprocess.run", fake_run)
    result = probe_hdr("ffmpeg", "nvidia", None, 1, "h264_nvenc", ["-gpu", "1"], source="hevc")
    assert {key: p.name for key, p in result.items()} == (
        {"smpte2084": expected, "arib-std-b67": expected} if expected else {}
    )
    assert len(calls) == 2 * min(3, failures + 1)


def test_quick_sync_does_not_claim_unusable_decoders(monkeypatch):
    hardware = HardwareAcceleration()
    monkeypatch.setattr(hardware, "_test_encoder", lambda *_: True)
    monkeypatch.setattr(hardware, "_test_gpu_decoder", lambda codec, *a, backend: backend == "qsv" and codec == "h264")
    (device,) = hardware._detect_qsv_devices("h264_qsv libx264 libx265", "h264_qsv hevc_qsv", "qsv")
    assert device.decoders == {"h264"}


def test_vaapi_driver_claim_does_not_override_failed_decode(monkeypatch, tmp_path):
    hardware = HardwareAcceleration()
    monkeypatch.setattr(Path, "glob", lambda *_: [tmp_path / "renderD128"])
    monkeypatch.setattr(hardware, "_vaapi_device_name", lambda *_: "GPU")
    monkeypatch.setattr(hardware, "_test_vaapi_encoder", lambda *_: True)
    monkeypatch.setattr(hardware, "_vainfo", lambda _: ({"h264", "hevc", "av1"}, None))
    monkeypatch.setattr(hardware, "_ffmpeg_vaapi_decoders", lambda *_: {"h264"})
    (device,) = hardware._detect_vaapi_devices("h264_vaapi libx264 libx265", "vaapi")
    assert device.decoders == {"h264", "av1"}


def test_hdr_detection_keeps_codec_and_transfer_results_separate(monkeypatch):
    hardware = HardwareAcceleration()
    device = HardwareDevice(
        id="vaapi:0",
        type="vaapi",
        name="AMD",
        path="/dev/dri/renderD128",
        encoders={"h264": "h264_vaapi"},
        decoders={"hevc", "vp9", "av1"},
    )

    def fake_run(cmd, **kwargs):
        if "-vf" not in cmd:
            return CompletedProcess(cmd, 0, stdout=cmd[cmd.index("-c:v") + 1].encode())
        vf = cmd[cmd.index("-vf") + 1]
        ok = kwargs["input"] == b"libsvtav1" and "libplacebo" in vf and "arib-std-b67" in vf
        return CompletedProcess(cmd, 0 if ok else 1, stdout=b"video" if ok else b"", stderr=b"")

    monkeypatch.setattr("app.services.transcoding.hdr.subprocess.run", fake_run)
    hardware._probe_hdr_paths(device, "libsvtav1 libvpx-vp9 libx265")
    assert {key: graph.name for key, graph in device.hdr.items()} == {("av1", "arib-std-b67"): "vaapi-vulkan"}


def test_vaapi_virtual_node_uses_vainfo_adapter(monkeypatch):
    hardware = HardwareAcceleration()
    node = Path("/dev/dri/renderD128")
    output = (
        "vainfo: Driver version: Mesa Gallium driver 26.1.6 for D3D12 (AMD Radeon RX 5700 XT)\n"
        "VAProfileHEVCMain : VAEntrypointVLD\n"
    )
    monkeypatch.setattr(
        "app.services.transcoding.hardware.subprocess.run", lambda cmd, **_: CompletedProcess(cmd, 0, output, "")
    )
    monkeypatch.setattr(Path, "resolve", lambda _: Path("/devices/platform/vgem.0"))
    decoders, adapter = hardware._vainfo(node)
    assert decoders == {"hevc"}
    assert hardware._vaapi_device_name(node, adapter) == "VAAPI - AMD Radeon RX 5700 XT (D3D12)"


DRM_WARNING = (
    b"amdgpu: os_same_file_description couldn't determine if two DRM fds reference the same file description.\n"
    b"If they do, bad things may happen!\n"
)


@pytest.mark.parametrize(
    ("status", "data", "error", "count", "warning"),
    [
        (0, b"stream", b"", b"48\n", ""),
        (0, b"stream", DRM_WARNING, b"48\n", ""),
        (0, b"partial", DRM_WARNING, b"2\n", "expected 48"),
        (0, b"partial", DRM_WARNING + b"vaEndPicture failed", None, "vaEndPicture"),
        (0, b"stream", b"", b"2\n", "expected 48"),
        (0, b"", b"", None, "no encoded data"),
        (-11, b"", b"", None, "exit -11"),
        (0, b"partial", b"vaEndPicture failed", None, "vaEndPicture"),
        (1, b"partial", b"vaEndPicture failed", None, "vaEndPicture"),
    ],
)
def test_vaapi_requires_complete_animated_sequence(monkeypatch, caplog, status, data, error, count, warning):
    def run(cmd, **kwargs):
        if "-count_frames" in cmd:
            assert count is not None
            assert kwargs["input"] == data
            return CompletedProcess(cmd, 0, count, b"")
        assert "testsrc2=s=1280x720:r=24:d=2" in cmd
        assert cmd[cmd.index("-frames:v") + 1] == "48"
        assert "-xerror" in cmd
        return CompletedProcess(cmd, status, data, error)

    monkeypatch.setattr("app.services.transcoding.hardware.subprocess.run", run)
    assert HardwareAcceleration()._test_vaapi_encoder("renderD128", "hevc_vaapi") is (not warning)
    assert warning in caplog.text


def test_vaapi_timeout_excludes_only_broken_encoder(monkeypatch, caplog):
    def run(cmd, **kwargs):
        if "hevc_vaapi" in cmd:
            raise TimeoutExpired(cmd, kwargs["timeout"], output=b"partial")
        return CompletedProcess(cmd, 0, b"48" if "-count_frames" in cmd else b"stream", b"")

    hardware = HardwareAcceleration()
    monkeypatch.setattr(
        Path, "glob", lambda self, pattern: [Path("/dev/dri/renderD128")] if pattern == "renderD*" else []
    )
    monkeypatch.setattr(hardware, "_vaapi_pci_slot", lambda _: None)
    monkeypatch.setattr(hardware, "_vainfo", lambda _: (set(), None))
    monkeypatch.setattr("app.services.transcoding.hardware.subprocess.run", run)
    (device,) = hardware._detect_vaapi_devices("h264_vaapi hevc_vaapi", "vaapi")
    assert device.encoders == {"h264": "h264_vaapi"}
    assert device.name == "VAAPI renderD128"
    assert "hevc_vaapi on /dev/dri/renderD128 timed out during encode" in caplog.text


@pytest.mark.parametrize("nodes", [["renderD128"], ["renderD128", "renderD129"], ["renderD129"]])
def test_implicit_vulkan_is_only_probed_on_the_single_requested_gpu(monkeypatch, nodes):
    from app.services.transcoding.hdr import hdr_candidates

    monkeypatch.setattr(Path, "glob", lambda *_: [Path("/dev/dri") / node for node in nodes])
    monkeypatch.setattr(Path, "exists", lambda path: str(path) != "/dev/nvidiactl")
    pipelines = list(hdr_candidates("vaapi", "smpte2084", "/dev/dri/renderD128", None))
    implicit = [p for p in pipelines if p.name == "vaapi-libplacebo"]
    assert bool(implicit) == (nodes == ["renderD128"])
    if implicit:
        assert "-filter_hw_device" not in implicit[0].input_args
        assert "drm=dr:/dev/dri/renderD128" in implicit[0].input_args
        assert "hwdownload" not in implicit[0].filters
