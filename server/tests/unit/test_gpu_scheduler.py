"""Simulated heterogeneous systems, including one PCI device with two APIs."""

import asyncio
from dataclasses import replace
from time import monotonic

import pytest

from app.models.settings import GpuRule
from app.services.transcoding.commands import HlsCommandOptions
from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice
from app.services.transcoding.hdr import HdrPipeline
from app.services.transcoding.scheduling import Scheduler, work
from app.services.transcoding.telemetry import Reading

HD = HlsCommandOptions(
    "input", "list", "pattern", source_video_codec="h264", width=1920, height=1080, real_frame_rate=30
)
AV1 = replace(
    HD, source_video_codec="av1", width=3840, height=2160, depth=10, profile="Main", source_pixel_format="yuv420p10le"
)


@pytest.fixture
def pool():
    hw = HardwareAcceleration(selected_device="auto")
    hw._detected = True
    hw.devices = [
        HardwareDevice(
            "nv",
            "nvidia",
            "NVIDIA",
            index=2,
            encoders={"h264": "h264_nvenc"},
            decoders={"h264", "hevc", "av1"},
            pci="A",
        ),
        HardwareDevice(
            "intel",
            "qsv",
            "Intel",
            path="/dev/dri/renderD129",
            encoders={"h264": "h264_qsv"},
            decoders={"h264", "hevc"},
            pci="B",
            integrated=True,
        ),
        HardwareDevice(
            "va",
            "vaapi",
            "Intel",
            path="/dev/dri/renderD129",
            encoders={"h264": "h264_vaapi"},
            decoders={"h264", "hevc"},
            pci="B",
            integrated=True,
        ),
    ]
    s = Scheduler(hw)
    s.policy.devices = {"A": GpuRule(sessions=1), "B": GpuRule(sessions=1)}
    return s


@pytest.mark.parametrize("order", [(HD, AV1), (AV1, HD)])
def test_reserve_specialized_device_in_both_arrival_orders(pool, order):
    assert work(AV1) > work(HD)
    for o in order:
        c = pool.reserve(o.source_video_codec, o).choice
        assert c.key == ("A" if o == AV1 else "B")
        cmd = pool.command(c, o)
        if c.key == "A":
            assert cmd[cmd.index("-gpu") + 1] == "2"
        else:
            assert cmd[cmd.index("-qsv_device") + 1] == "/dev/dri/renderD129"
    assert pool.pick(HD).reason == "capacity"


async def test_simultaneous_starts_share_one_hardware_budget(pool, monkeypatch):
    monkeypatch.setattr("app.services.transcoding.telemetry.sample", lambda _: {})

    async def start(index):
        await pool.sample()
        return pool.reserve(str(index), HD).choice.key

    assignments = await asyncio.gather(*(start(i) for i in range(10)))
    assert sorted(assignments) == ["A", "B"] + ["software"] * 8
    pool.jobs.clear()
    assert pool.pick(HD).device


def test_manual_offline_memory_and_no_hardware(pool):
    pool.hardware.selected_device = "nv"
    assert pool.pick(HD).key == "A"
    pool.readings["A"] = Reading(free_mb=70)
    assert not pool.pick(HD).device
    pool.readings["A"] = Reading(offline=True)
    assert pool.pick(HD).reason == "unavailable"
    pool.hardware.selected_device = "auto"
    pool.policy.devices["B"].enabled = False
    assert not pool.pick(HD).device
    pool.hardware.devices = []
    assert "libx264" in pool.command(pool.pick(HD), HD)


def test_exact_hdr_pipeline_and_scoped_failure(pool):
    o = replace(AV1, source_video_codec="hevc", source_color_transfer="smpte2084")
    pool.hardware.devices[0].hdr["hevc", "smpte2084"] = HdrPipeline("cuda", (), "scale_cuda", "tonemap_cuda", "cuda")
    c = pool.reserve("job", o).choice
    assert c.path == "cuda"
    pool.reject("job", c)
    assert pool.pick(o, ignore="job").level == 1
    assert pool.pick(AV1, ignore="job").level == 4
    pool.confirm("job")
    assert "3840x2160" in pool.snapshot().verified["nv"][0]


def test_energy_prioritizes_igpu_and_avoids_overload(pool):
    pool.hardware.devices[0].decoders.remove("av1")
    pool.policy.strategy = "energy"
    pool.readings["A"] = Reading(sleeping=True)
    assert pool.pick(HD).key == "B"
    pool.readings["B"] = Reading(busy=100)
    assert pool.pick(HD).key == "A"


def test_saturation_and_migration_cooldown(pool):
    pool.policy.devices["B"].enabled = False
    first = pool.reserve("movie", HD)
    waiting = pool.reserve("rare", AV1)
    assert waiting.choice.key == "software"
    pool.policy.devices["B"].enabled = True
    dest = pool.plan("movie")
    assert dest.key == "B" and dest.reason == "scarcity"
    first.target = dest
    assert not pool.pick(HD).device
    first.choice, first.target = dest, None
    assert pool.plan("rare").key == "A"
    waiting.cooldown = monotonic() + 30
    assert pool.plan("rare") is None


def test_consolidation_requires_speed_and_meaningful_savings(pool):
    pool.policy.devices["B"].sessions = 3
    pool.policy.devices["B"].enabled = False
    first = pool.reserve("1", HD)
    pool.policy.devices["B"].enabled = True
    pool.reserve("2", HD)
    first.since -= 150
    first.speed = 0.9
    assert pool.plan("1") is None
    first.speed = 3
    pool.readings["A"] = Reading(watts=6)
    assert pool.plan("1") is None
    pool.readings["A"] = Reading(watts=35)
    assert pool.plan("1").reason == "consolidate"
    pool.policy.strategy = "performance"
    assert pool.plan("1") is None


def test_sustained_slowdown_only(pool):
    lease = pool.reserve("1", HD)
    lease.slow_since = monotonic()
    assert pool.plan("1") is None
    lease.slow_since -= 15
    assert pool.plan("1").reason == "overload"
    pool.hardware.selected_device = "intel"
    assert pool.plan("1") is None


def test_driver_sessions_and_pending_reservations_are_additive(pool):
    pool.policy.devices["A"].sessions = 2
    pool.readings["A"] = Reading(sessions=1)
    pool.reserve("1", AV1)
    assert pool.pick(AV1).key == "B"


def test_learn_driver_limit_without_disabling_existing_streams(pool):
    pool.policy.devices["A"].sessions = 0
    pool.reserve("1", AV1)
    second = pool.reserve("2", AV1)
    pool.reject("2", second.choice, "OpenEncodeSessionEx failed")
    del pool.jobs["2"]
    assert pool.pick(AV1).key == "B"
    del pool.jobs["1"]
    assert pool.pick(AV1).key == "A"


def test_driver_telemetry_and_unknown_values(monkeypatch):
    from app.services.transcoding import telemetry

    monkeypatch.setattr(telemetry, "nvidia", lambda *_: [["0", "GPU-test", "8", "91", "N/A", "4400", "24.5", "2"]])
    value = telemetry.sample([("pci", "nvidia:GPU-test", None)])["pci"]
    assert (value.busy, value.free_mb, value.watts, value.sessions) == (91, 4400, 24.5, 2)
    assert telemetry.number("N/A") is None
    assert telemetry.number("nan") is None


def test_resolution_and_profile_evidence_break_tie(pool):
    stream = replace(AV1, source_video_codec="hevc", profile="Main 10")
    pool.profiles = {
        ("nv", "hevc", "Main 10", 10): "scale_cuda",
        ("intel", "hevc", "Main 10", 10): "",
        ("va", "hevc", "Main 10", 10): "",
    }
    assert pool.pick(stream).key == "A"
    assert pool.pick(HD).key == "B"


def test_aac_preroll_does_not_change_requested_video_or_subtitle_selection(pool):
    o = replace(
        HD,
        start_time=24,
        audio_offset=-2048 / 48000,
        video_stream_index=2,
        audio_stream_index=4,
        subtitle_stream_index=7,
        subtitle_filter_index=1,
        video_bitrate=3000000,
    )
    cmd = pool.command(pool.pick(o), o)
    assert float(cmd[cmd.index("-ss") + 1]) == pytest.approx(23.957333)
    assert "0:2" in cmd and "0:4" in cmd
    filters = cmd[cmd.index("-vf") + 1]
    assert "trim=start=24" in filters and "stream_index=1" in filters
    assert cmd[cmd.index("-b:v") + 1] == "3000000"


def test_explicit_physical_order_respects_pipeline_capacity_and_disable(pool):
    pool.policy.order = ["A", "B"]
    assert pool.pick(HD).key == "A"
    pool.readings["A"] = Reading(busy=97)
    assert pool.pick(HD).key == "B"
    pool.readings.clear()
    pool.policy.order = ["B", "A"]
    assert pool.pick(AV1).key == "A"
    pool.policy.devices["B"].enabled = False
    assert pool.pick(HD).key == "A"
    pool.policy.devices["A"].enabled = False
    assert pool.pick(HD).key == "software"


def test_global_switch_overrides_saved_order(pool):
    pool.policy.order = ["A", "B"]
    pool.hardware.selected_device = "software"
    assert pool.pick(HD).key == "software"
    pool.hardware.selected_device = "auto"
    assert pool.pick(HD).key == "A"
    pool.policy.order = []
    assert pool.pick(HD).key == "B"


def test_default_order_prefers_integrated_then_lower_board_power(pool):
    high, integrated, _ = pool.hardware.devices
    high.power_limit = 220
    low = replace(high, id="low", pci="C", power_limit=60)
    pool.hardware.devices = [high, low, integrated]
    assert [d.id for d in pool.hardware.status().devices] == ["intel", "low", "nv"]
    assert pool.pick(AV1).id == "low"


@pytest.mark.parametrize(
    ("speeds", "reserves", "expected"),
    [
        ((1.2, 0.7, 0.4), (26, 25, 23), True),
        ((0.75, 0.75, 0.75), (16, 15, 14), True),
        ((1.2, 0.7, 0.4), (100, 99, 97), False),
        ((1.2, 0.7, 0.4), (15, 16, 17), False),
        ((0.9, 0.7, 1.3), (16, 15, 14), False),
    ],
)
def test_forecast_requires_sustained_drain_and_no_recovery(pool, monkeypatch, speeds, reserves, expected):
    lease = pool.reserve("movie", HD)
    now = 100
    monkeypatch.setattr("app.services.transcoding.scheduling.monotonic", lambda: now)
    for i, (speed, reserve) in enumerate(zip(speeds, reserves, strict=True)):
        now += 3
        lease.speed = speed
        lease.measured_at = now
        pool.observe_buffer("movie", 3 * i, reserve, False)
        if i < 2:
            assert not lease.at_risk(now)
    choice = pool.plan("movie", rescue_only=reserves[-1] < 20)
    assert bool(choice) == expected
    if choice:
        assert choice.reason == "overload"
        pool.readings[choice.key] = Reading(busy=80)
        assert not pool.plan("movie", rescue_only=True)
    pool.observe_buffer("movie", 200, 1, False)
    assert not lease.at_risk(now)


def test_short_buffer_never_triggers_discretionary_move(pool):
    pool.policy.devices["B"].enabled = False
    pool.reserve("1", HD)
    pool.reserve("2", AV1)
    pool.policy.devices["B"].enabled = True
    assert pool.plan("1").reason == "scarcity"
    assert pool.plan("1", rescue_only=True) is None


def test_shared_reservations_aliases_and_external_pressure(pool):
    nv, qsv, _va = pool.hardware.devices
    pool.inventory.cards = [nv, qsv]
    pool.readings["A"] = Reading(busy=82)
    assert pool.reserve_background("intro") is qsv
    assert pool.reserve_background("thumbnail:h264:8") is None
    pool.readings["A"] = Reading(busy=12)
    assert pool.reserve_background("credits") is nv
    pool.release_background(qsv)
    assert pool.reserve("viewer", HD).choice.key == "B"
    assert pool.reserve_background("intro") is None
    pool.release_background(nv)
    pool.jobs.clear()
    pool.policy.devices["B"].enabled = False
    nv.encoders.clear()
    assert pool.reserve_background("thumbnail:h264:8") is nv
    assert not pool.pick(HD).device


def test_pressure_includes_container_and_has_hysteresis(pool):
    pool.inventory.cards = pool.hardware.devices[:2]
    p = pool.pressure
    p.update([(0, 0), (0, 0)])
    p.update([(10, 100), (81, 100)])
    assert p.high and not p.critical
    assert pool.pick(HD).key == "A"
    assert pool.candidates("intro") == [pool.hardware.devices[0]]
    p.update([(20, 200), (150, 200)])
    assert p.high
    p.update([(115, 300), (160, 300)])
    assert p.critical and not pool.candidates("credits")
    p.update([(140, 400), (165, 400)])
    assert not p.high and not p.critical


def test_backoff_is_specific_and_reversible(pool, monkeypatch):
    nv = pool.hardware.devices[0]
    pool.inventory.cards = [nv]
    pool.reject_capability(nv, "intro")
    assert not pool.candidates("intro")
    assert pool.candidates("credits") == [nv]
    assert pool.pick(AV1).device is nv
    monkeypatch.setattr("app.services.transcoding.scheduling.monotonic", lambda: monotonic() + 310)
    assert pool.candidates("intro") == [nv]


async def test_thumbnail_only_learns_after_successful_cpu_retry(pool, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from app.models import MediaFile
    from app.services import thumbnails

    pool.hardware.selected_device = "nv"
    monkeypatch.setattr(thumbnails, "get_transcoder", lambda: Mock(scheduler=pool))
    monkeypatch.setattr(pool, "sample", AsyncMock())
    capture = AsyncMock(side_effect=[None, None, None, "ok"])
    monkeypatch.setattr(thumbnails.video_budget, "run", capture)
    file = MediaFile(file_path="test", codec="hevc")
    assert not await thumbnails._capture(file, False, 10)
    assert not pool.rejected and not pool.background
    assert await thumbnails._capture(file, False, 10) == "ok"
    assert not pool.background
    assert not pool.candidates("thumbnail:hevc:10")
    assert pool.candidates("thumbnail:hevc:8")
    assert pool.pick(HD).device


def test_duplicate_models_get_independent_vulkan_slots(pool, monkeypatch):
    from app.services.segments import vulkan
    from app.services.transcoding.balancing import bind

    nv = pool.hardware.devices[0]
    other = replace(nv, id="nv2", pci="C")
    slots = [{"vendor": 0x10DE, "model": 42, "name": "NVIDIA", "integrated": False, "ordinal": i} for i in range(2)]
    a, b = bind([nv, other], slots)
    assert a.adapter != b.adapter
    monkeypatch.setattr(vulkan, "adapters", lambda: enumerate(slots))
    monkeypatch.setenv("FERELIX_ANALYSIS_ADAPTER", "[4318,42,1]")
    assert vulkan.select("nvidia") == 1
    monkeypatch.setattr(vulkan, "adapters", lambda: enumerate(slots[:1]))
    with pytest.raises(RuntimeError):
        vulkan.select("nvidia")


def test_bad_file_does_not_disable_other_transcodes(pool):
    pool.hardware.selected_device = "nv"
    c = pool.reserve("bad", HD).choice
    pool.reject("bad", c, "Invalid data found when processing input")
    assert not pool.pick(HD, ignore="bad").device
    assert pool.pick(replace(HD, input_path="unrelated"), ignore="bad").level == 4


def test_device_loss_excludes_both_driver_interfaces(pool):
    c = pool.reserve("lost", HD).choice
    assert c.key == "B"
    pool.reject("lost", c, "device lost")
    assert pool.pick(HD, ignore="lost").key == "A"
    assert {"intel", "va"} <= pool.failed.keys()


async def test_worker_reports_successful_software_fallback(pool, monkeypatch):
    from pathlib import Path
    from unittest.mock import AsyncMock, Mock

    from app.services.segments import engine

    async def spawn(*args, env, **kwargs):
        await asyncio.to_thread(Path(env["FERELIX_GPU_FALLBACK"]).touch)
        return Mock(returncode=0, communicate=AsyncMock(return_value=(b"[]", None)))

    monkeypatch.setattr(engine.background_process, "spawn", spawn)
    monkeypatch.setattr(engine, "get_transcoder", lambda: Mock(scheduler=pool))
    nv = pool.hardware.devices[0]
    assert await engine._worker("openings", nv) == []
    assert not pool.eligible(nv, "intro")
    assert pool.eligible(nv, "credits")


def test_amf_download_does_not_outrank_a_resident_gpu_pipeline(pool):
    amf = HardwareDevice("amd", "amf", "Radeon", encoders={"h264": "h264_amf"}, decoders={"h264"}, pci="C")
    pool.hardware.devices.append(amf)
    pool.policy.order = ["C"]
    assert pool.pick(HD).key != "C"
    choice = pool.pick(HD, only="C")
    assert choice.level == 2
    assert "hwdownload" in " ".join(pool.command(choice, HD))
