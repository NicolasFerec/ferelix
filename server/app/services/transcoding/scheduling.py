"""One event loop owns all leases. Ranking and reservation never yield."""

import asyncio
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from time import monotonic

from pydantic import BaseModel

from app.models.settings import GpuPolicy, GpuRule
from app.services.transcoding import telemetry
from app.services.transcoding.balancing import Inventory, Pressure
from app.services.transcoding.commands import HlsCommandBuilder, HlsCommandOptions
from app.services.transcoding.hardware import HardwareAcceleration, HardwareDevice, normalize_video_codec
from app.services.transcoding.hdr import HDR_TRANSFERS


class Decision(BaseModel):
    time: datetime
    job: str
    device: str
    previous: str | None
    reason: str
    stream: str
    path: str
    load: float
    estimated_watts: float


class Allocation(BaseModel):
    job: str
    stream: str
    device: str
    speed: float | None
    moving: bool


class GpuSnapshot(BaseModel):
    readings: dict[str, telemetry.Reading]
    jobs: list[Allocation]
    history: list[Decision]
    verified: dict[str, list[str]]
    quarantined: list[str]


def describe(o: HlsCommandOptions) -> str:
    return (
        f"{o.source_video_codec} {o.profile or ''} {o.depth or '?'}b {o.source_pixel_format or ''} {o.width or '?'}x{o.height or '?'} {o.source_color_transfer or ''} → {o.video_codec} {o.max_width or '*'}x{o.max_height or '*'}"
        + (" + CC" if o.subtitle_stream_index is not None else "")
    )


def work(o: HlsCommandOptions) -> float:
    pixels = (o.width or 1920) * (o.height or 1080)
    fps = o.real_frame_rate or 30
    output = min(o.max_width or 99999, o.width or 1920) * min(o.max_height or 99999, o.height or 1080)
    cost = (pixels * 0.55 + output * 0.45) * fps / (1920 * 1080 * 30)
    return (
        max(0.25, cost) * (1.35 if o.source_color_transfer in HDR_TRANSFERS else 1) * (1.2 if (o.depth or 8) > 8 else 1)
    )


@dataclass
class Choice:
    device: HardwareDevice | None = None
    level: int = 0
    path: str = "CPU"
    score: float = 0
    load: float = 0
    watts: float = 0
    reason: str = "unsupported"

    @property
    def id(self) -> str:
        return self.device.id if self.device else "software"

    @property
    def key(self) -> str:
        return self.device.physical_id if self.device else "software"


@dataclass
class Lease:
    options: HlsCommandOptions
    choice: Choice
    since: float
    speed: float | None = None
    slow_since: float | None = None
    cooldown: float = 0
    target: Choice | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    stopping: bool = False
    failures: int = 0
    measured_at: float = 0
    duration: float = 0
    # Compare heartbeat samples, not progress ticks: the playhead moves in steps.
    samples: deque[tuple[float, float, float, float]] = field(default_factory=lambda: deque(maxlen=8))

    def at_risk(self, now: float) -> bool:
        if len(self.samples) < 3 or now - self.samples[-1][0] > 6:
            return False
        end, position, ahead, speed = self.samples[-1]
        earlier = [sample for sample in self.samples if 5 <= end - sample[0] <= 12]
        if not earlier:
            return False
        start, previous, reserve, initial_speed = earlier[0]
        if position <= previous or ahead >= reserve or speed >= 1:
            return False
        drain = (reserve - ahead) / (end - start)
        # A declining rate with less than a minute of runway, or an already
        # short buffer that is still draining at a sustained sub-real-time rate.
        return (initial_speed - speed >= 0.1 and ahead <= 60 * drain) or (ahead < 20 and drain >= 0.1)


class Scheduler:
    def __init__(self, hardware: HardwareAcceleration):
        self.hardware = hardware
        self.policy = GpuPolicy()
        self.jobs: dict[str, Lease] = {}
        self.readings: dict[str, telemetry.Reading] = {}
        self.history: deque[Decision] = deque(maxlen=100)
        self.session_limits: dict[str, tuple[int, float]] = {}
        self.failed: dict[str, float] = {}
        self.rejected: dict[tuple[str, str], float] = {}
        self.profiles: dict[tuple[str, str, str, int], str] = {}
        self.verified: dict[str, deque[str]] = {}
        self.inventory = Inventory()
        self.pressure = Pressure()
        self.background: dict[str, str] = {}
        self.used: dict[str, float] = {}
        self.sampled = -1e9
        self.lock = asyncio.Lock()

    async def sample(self, *, background=False) -> None:
        async with self.lock:
            await self.pressure.sample(warm=background)
            if monotonic() - self.sampled < 4:
                return
            devices = [(d.physical_id, d.id, d.path) for d in self.hardware.devices]
            self.readings = await asyncio.to_thread(telemetry.sample, devices)
            self.sampled = monotonic()

    def integrated(self, device: HardwareDevice) -> bool:
        return device.integrated or any(
            d.physical_id == device.physical_id and d.integrated for d in self.inventory.cards
        )

    def eligible(self, d: HardwareDevice, capability: str) -> bool:
        key = d.physical_id
        now = monotonic()
        return (
            self.hardware.selected_device in ("auto", d.id)
            and self.policy.devices.get(key, GpuRule()).enabled
            and not self.readings.get(key, telemetry.Reading()).offline
            and self.failed.get(d.id, 0) <= now
            and self.rejected.get((d.id, capability), 0) <= now
        )

    def reject_capability(self, device: HardwareDevice, capability: str) -> None:
        now = monotonic()
        self.rejected = {k: t for k, t in self.rejected.items() if t > now}
        self.rejected[device.id, capability] = now + 300

    def load(self, device: HardwareDevice) -> float:
        key = device.physical_id
        reading = self.readings.get(key)
        busy = reading.busy if reading else None
        return max((busy / 100 if busy is not None else 0.15), 0.45 if key in self.background else 0)

    def candidates(self, capability: str) -> list[HardwareDevice]:
        if self.jobs or self.pressure.critical or (self.pressure.high and self.background):
            return []
        codec = capability.split(":")[1] if capability.startswith("thumbnail:") else None
        devices = self.hardware.devices if codec else self.inventory.cards
        ranked = []
        for d in devices:
            key = d.physical_id
            if key in self.background or not self.eligible(d, capability):
                continue
            if codec and (codec not in d.decoders or d.type not in ("nvidia", "vaapi", "qsv", "amf")):
                continue
            if self.pressure.high and self.integrated(d):
                continue
            r = self.readings.get(key, telemetry.Reading())
            load = self.load(d)
            if r.sessions or load > 0.65 or (not d.integrated and r.free_mb is not None and r.free_mb < 256):
                continue
            rule = self.policy.devices.get(key, GpuRule())
            order = self.policy.order
            rank = order.index(key) if key in order else len(order)
            score = load * 100 - rule.priority * 6
            if self.integrated(d):
                score += -10 if self.policy.strategy == "energy" else 20
            if r.sleeping and self.policy.strategy != "performance":
                score += 15
            ranked.append(((score, rank, self.used.get(key, 0)), d))
        return [d for _, d in sorted(ranked, key=lambda pair: pair[0])]

    def reserve_background(self, capability: str) -> HardwareDevice | None:
        if not (cards := self.candidates(capability)):
            return None
        device = cards[0]
        self.background[device.physical_id] = capability
        self.used[device.physical_id] = monotonic()
        return device

    def release_background(self, device: HardwareDevice | None):
        if device:
            self.background.pop(device.physical_id, None)

    async def analysis_capacity(self, limit: int, cpu: bool) -> int:
        if not cpu and self.hardware.selected_device != "software":
            await self.inventory.refresh(self)
        await self.sample(background=True)
        if self.pressure.critical or self.jobs:
            return 0
        if cpu or not self.inventory.cards or self.hardware.selected_device == "software":
            return min(limit, 1) if self.pressure.high else limit
        free = {d.physical_id for kind in ("intro", "credits") for d in self.candidates(kind)}
        if self.pressure.high:
            return min(limit, int(bool(free or self.background)))
        return min(limit, max(1, len(free) + len(self.background)))

    def snapshot(self) -> GpuSnapshot:
        verified = {k: list(v) for k, v in self.verified.items()}
        for (device, codec, profile, depth), path in self.profiles.items():
            if path:
                verified.setdefault(device, []).append(
                    f"{codec} {profile} {depth}b 3840x2160 → {path} → h264 1920x1080"
                )
        return GpuSnapshot(
            readings=self.readings,
            jobs=[
                Allocation(
                    job=j, stream=describe(l.options), device=l.choice.id, speed=l.speed, moving=l.target is not None
                )
                for j, l in self.jobs.items()
            ],
            history=list(self.history),
            verified=verified,
            quarantined=[k for k, t in self.failed.items() if t > monotonic()],
        )

    def record(self, job: str, c: Choice, reason: str, previous: str | None = None) -> None:
        self.history.appendleft(
            Decision(
                time=datetime.now(UTC),
                job=job,
                device=c.id,
                previous=previous,
                reason=reason,
                stream=describe(self.jobs[job].options),
                path=c.path,
                load=round(c.load, 2),
                estimated_watts=round(c.watts, 1),
            )
        )

    def reserve(self, job: str, o: HlsCommandOptions) -> Lease:
        if job in self.jobs:
            raise ValueError("Duplicate video reservation")
        choice = self.pick(o)
        lease = self.jobs[job] = Lease(o, choice, monotonic())
        self.record(job, choice, choice.reason)
        return lease

    def reject(self, job: str, c: Choice, error: str = "") -> None:
        stream = describe(self.jobs[job].options)
        now = monotonic()
        if any(
            marker in error.lower()
            for marker in (
                "openencodesessionex failed",
                "too many sessions",
                "no free encoding session",
                "session limit",
            )
        ):
            used = sum(l.choice.key == c.key for j, l in self.jobs.items() if j != job)
            self.session_limits[c.key] = (used, now + 60)
            self.record(job, c, "capacity")
            return
        if c.device:
            if any(m in error.lower() for m in ("device lost", "device removed", "device unavailable")):
                for board in self.hardware.devices:
                    if board.physical_id == c.key:
                        self.failed[board.id] = now + 60
            elif any(
                m in error.lower() for m in ("invalid data found", "no such file", "permission denied", "corrupt input")
            ):
                self.reject_capability(c.device, "input:" + self.jobs[job].options.input_path)
            elif c.level > 1:
                self.reject_capability(c.device, stream)
            else:
                self.reject_capability(c.device, "encode:" + normalize_video_codec(self.jobs[job].options.video_codec))
        self.record(job, c, "failure")

    def confirm(self, job: str) -> None:
        lease = self.jobs[job]
        if lease.choice.device:
            known = self.verified.setdefault(lease.choice.id, deque(maxlen=24))
            value = describe(lease.options) + " · " + lease.choice.path
            if value not in known:
                known.appendleft(value)

    def progress(self, job: str, duration: float, paused: bool) -> None:
        lease = self.jobs.get(job)
        if not lease:
            return
        now = monotonic()
        elapsed = now - lease.measured_at
        if paused or elapsed > 5:
            lease.measured_at, lease.duration = now, duration
            lease.slow_since = lease.speed = None
            lease.samples.clear()
        elif elapsed >= 1:
            rate = max(0, (duration - lease.duration) / elapsed)
            lease.speed = round(rate if lease.speed is None else 0.7 * lease.speed + 0.3 * rate, 2)
            lease.slow_since = (lease.slow_since or now) if lease.speed < 1.05 else None
            lease.measured_at, lease.duration = now, duration

    def observe_buffer(self, job: str, position: float, ahead: float, paused: bool) -> None:
        lease = self.jobs.get(job)
        if not lease:
            return
        now = monotonic()
        if paused or lease.speed is None or now - lease.measured_at > 5:
            lease.samples.clear()
            return
        if lease.samples:
            last, previous, _, _ = lease.samples[-1]
            elapsed = now - last
            if elapsed > 6 or position < previous or position - previous > 2 * elapsed + 1:
                lease.samples.clear()
            elif elapsed < 1:
                return
        lease.samples.append((now, position, ahead, lease.speed))

    def _path(self, d: HardwareDevice, o: HlsCommandOptions) -> tuple[int, str]:
        src = normalize_video_codec(o.source_video_codec)
        if (
            self.rejected.get((d.id, describe(o)), 0) > monotonic()
            or src not in d.decoders
            or o.subtitle_stream_index is not None
        ):
            return 1, "CPU → " + d.encoders[normalize_video_codec(o.video_codec)]
        transfer = HlsCommandBuilder._hdr_transfer(o, src)
        if transfer and (pipeline := d.hdr.get((src, transfer))):
            return 1 + pipeline.priority, pipeline.name
        if o.source_color_transfer in HDR_TRANSFERS:
            return 1, "CPU HDR → " + d.type
        if d.type == "amf":
            # The D3D11 path downloads frames for software scaling before AMF.
            return 2, "d3d11va → CPU → amf"
        return 4, {"nvidia": "scale_cuda", "vaapi": "scale_vaapi", "qsv": "scale_qsv"}.get(d.type, d.type)

    def _full(self, key: str, active: list[Lease], occupied: int, requested: float) -> bool:
        rule = self.policy.devices.get(key, GpuRule())
        reading = self.readings.get(key, telemetry.Reading())
        learned, expiry = self.session_limits.get(key, (0, 0))
        if (rule.sessions and occupied >= rule.sessions) or (monotonic() < expiry and len(active) >= learned):
            return True
        pending = sum(96 + 48 * work(l.options) for l in active if l.target or l.since > self.sampled)
        return requested > 0 and reading.free_mb is not None and reading.free_mb < pending + requested

    def pick(self, o: HlsCommandOptions, *, exclude: str = "", ignore: str = "", only: str = "") -> Choice:
        mode = self.hardware.selected_device
        if mode == "software":
            return Choice(reason="manual")
        candidates = []
        reason = "unsupported"
        strategy = self.policy.strategy
        devices = self.hardware.devices
        now = monotonic()
        for d in devices:
            key = d.physical_id
            if (
                key == exclude
                or (only and key != only)
                or mode not in ("auto", d.id)
                or normalize_video_codec(o.video_codec) not in d.encoders
            ):
                continue
            rule = self.policy.devices.get(key, GpuRule())
            r = self.readings.get(key, telemetry.Reading())
            if (
                not self.eligible(d, "encode:" + normalize_video_codec(o.video_codec))
                or self.rejected.get((d.id, "input:" + o.input_path), 0) > now
            ):
                reason = "unavailable"
                continue
            active = [
                l
                for j, l in self.jobs.items()
                if j != ignore and (l.choice.key == key or (l.target and l.target.key == key))
            ]
            # Jobs reserved after the sample are absent from driver counters.
            known = sum(lease.since <= self.sampled for lease in active)
            occupied = len(active) + max(
                0,
                (r.sessions or 0)
                - known
                - int(bool(ignore and ignore in self.jobs and self.jobs[ignore].choice.key == key)),
            )
            if self._full(key, active, occupied, 0 if d.integrated else 96 + 48 * work(o)):
                reason = "capacity"
                continue
            level, path = self._path(d, o)
            load = sum(work(l.options) for l in active) / 10
            load = max(
                load,
                self.load(d),
                max((1 / max(0.1, l.speed) for l in active if l.speed is not None and l.choice.key == key), default=0),
            )
            scarce = sum(
                1
                for cap in (set(d.decoders) | set(d.hdr))
                if not any(
                    other.physical_id != key
                    and other.available
                    and self.policy.devices.get(other.physical_id, GpuRule()).enabled
                    and (cap in other.decoders or cap in other.hdr)
                    for other in devices
                )
            )
            # Estimate incremental board power, including waking an idle discrete GPU.
            wake = 0 if occupied or (r.busy or 0) > 10 else (2 if d.integrated else 15) + (5 if r.sleeping else 0)
            watts = wake + work(o) * (3 if d.integrated else 7)
            if r.watts is not None and active:
                watts = wake + work(o) * r.watts / max(1, sum(work(l.options) for l in active))
            pressure = load + work(o) / 10
            score = load * (75 if strategy == "performance" else 32) + scarce * 25 - rule.priority * 6
            score += min(50, watts) * {"performance": 0, "balanced": 0.65, "energy": 1.6}[strategy]
            score += max(0, pressure - 0.9) * 100
            if any(l.slow_since and now - l.slow_since > 8 for l in active):
                score += 200
            profile = self.profiles.get((
                d.id,
                normalize_video_codec(o.source_video_codec),
                o.profile or "",
                o.depth or 8,
            ))
            if (
                level == 4
                and o.video_codec == "h264"
                and o.source_color_transfer not in HDR_TRANSFERS
                and (o.width or 0) >= 3840
                and profile is not None
            ):
                score += -5 if profile else 150
            if self.rejected.get((d.id, describe(o)), 0) > now:
                score += 10
            if any(describe(o) + " · " + path == v for v in self.verified.get(d.id, ())):
                score -= 4
            candidates.append(Choice(d, level, path, score, load, watts, "manual" if mode != "auto" else strategy))
        if not candidates:
            return Choice(reason=reason)
        # Do not keep piling up work on a saturated specialized device
        # while an alternate hardware encoder has spare capacity.
        viable = self._viable(candidates)
        best = min(
            viable or candidates, key=lambda c: (-c.level, c.score, c.watts, c.device.energy_order if c.device else ())
        )
        if mode == "auto" and self.policy.order:
            # An explicit order applies to equally capable paths with headroom.
            # Keep the automatic winner if every board is under pressure.
            preferred = self._preferred(viable, best, work(o))
            if preferred.key != best.key:
                return replace(preferred, reason="ordered")
        if mode == "auto":
            self._explain(best, candidates)
        return best

    def _viable(self, candidates: list[Choice]) -> list[Choice]:
        viable = [c for c in candidates if c.load < 1]
        if self.pressure.high:
            viable = [c for c in viable if c.device and not self.integrated(c.device)] or viable
        return [c for c in viable if c.load < 0.9] or viable

    def _preferred(self, candidates: list[Choice], best: Choice, demand: float) -> Choice:
        for key in self.policy.order:
            matching = [
                c
                for c in candidates
                if c.key == key
                and c.level == best.level
                and c.load < 0.9
                and (c.load == 0 or c.load + demand / 10 <= 1)
            ]
            if matching:
                return min(matching, key=lambda c: c.score)
        return best

    def _explain(self, best: Choice, candidates: list[Choice]) -> None:
        peers = [c for c in candidates if c.key != best.key]
        if any(c.load >= 1 and best.load < 1 for c in peers):
            best.reason = "headroom"
        elif any(c.level < best.level for c in peers):
            best.reason = "pipeline"
        elif any(c.load > best.load + 0.15 for c in peers):
            best.reason = "headroom"
        elif any(c.watts > best.watts + 4 for c in peers) and self.policy.strategy != "performance":
            best.reason = "energy"
        elif peers and best.device and any(c.device and c.device.decoders > best.device.decoders for c in peers):
            best.reason = "preserve"

    def plan(self, job: str, *, rescue_only: bool = False) -> Choice | None:
        lease = self.jobs[job]
        now = monotonic()
        if lease.target or now < lease.cooldown or self.hardware.selected_device != "auto":
            return None
        current = lease.choice
        dest = self.pick(lease.options, exclude=current.key)
        if not dest.device or dest.level < current.level or dest.load >= 0.9:
            return None
        if dest.load < 0.65 and (lease.at_risk(now) or (lease.slow_since and now - lease.slow_since > 10)):
            return replace(dest, reason="overload")
        if rescue_only:
            return None
        if dest.level > current.level:
            return replace(dest, reason="upgrade")
        if (
            not self.policy.devices.get(current.key, GpuRule()).enabled
            or self.readings.get(current.key, telemetry.Reading()).offline
        ):
            return replace(dest, reason="unavailable")
        for other in self.jobs.values():
            if other is lease or other.target:
                continue
            if self.pick(other.options, only=current.key, ignore=job).level > max(
                other.choice.level, self.pick(other.options).level
            ):
                return replace(dest, reason="scarcity")
        if (
            self.policy.strategy == "performance"
            or now - lease.since < 120
            or dest.load + work(lease.options) / 10 > 0.65
        ):
            return None
        if sum(l.choice.key == current.key for l in self.jobs.values()) != 1:
            return None
        if not any(l.choice.key == dest.key for l in self.jobs.values()):
            return None
        saved = self.readings.get(current.key, telemetry.Reading()).watts
        if saved is None:
            saved = 4 if current.device and current.device.integrated else 18
        # Amortize the overlap and seeking over at most the next five minutes.
        # Require a margin beyond the predicted one-off cost of the move.
        overlap_joules = (saved + dest.watts) * 12
        if saved - dest.watts > 8 and (saved - dest.watts) * 300 > 2 * overlap_joules and (lease.speed or 0) > 1.3:
            return replace(dest, reason="consolidate")
        return None

    def released(self, c: Choice) -> None:
        # A stopped NVENC process can still be counted in the cached snapshot.
        r = self.readings.get(c.key)
        if r and r.sessions:
            r.sessions -= 1

    def command(self, c: Choice, o: HlsCommandOptions) -> list[str]:
        # A private snapshot pins the graph, including across a concurrent re-probe.
        hw = HardwareAcceleration(self.hardware.ffmpeg_path, c.id)
        hw._detected = True
        if c.device:
            hw.devices = [replace(c.device, decoders=set(), hdr={}) if c.level == 1 else c.device]
        return HlsCommandBuilder(hw.ffmpeg_path, hw).build_transcode(o)
