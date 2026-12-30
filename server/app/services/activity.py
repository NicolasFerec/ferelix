"""Small, process-local activity snapshots shared by the API and live connections."""

from collections import Counter
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic
from typing import Literal

from pydantic import BaseModel

from app.services.jobs import running_background_ids, running_jobs
from app.services.server_build import SERVER_BUILD, ServerBuild

Kind = Literal["metadata", "artwork", "thumbnail", "export", "probe", "discovery", "segment_intro", "segment_credits"]


class AnalysisTarget(BaseModel, frozen=True):
    file_id: int
    item_id: int | None = None
    season_id: int | None = None
    title: str
    season: int | None = None
    episodes: tuple[int, ...] = ()
    episode_title: str | None = None


_work: Counter[tuple[Kind, int | None, int | None, AnalysisTarget | None]] = Counter()


@dataclass
class QueueProgress:
    """Process-local totals across worker batches. Remaining includes in-flight work."""

    remaining: int = 0
    done: int = 0
    sampled: float = 0

    def observe(self, remaining: int) -> None:
        self.sampled = monotonic()
        self.remaining = remaining
        if not remaining:
            self.done = 0

    def finish(self) -> None:
        self.done += 1
        self.remaining = max(0, self.remaining - 1)
        if not self.remaining:
            self.done = 0

    def needs_sample(self, minimum: int, seconds: float = 2) -> bool:
        return self.remaining < minimum or monotonic() - self.sampled >= seconds


queues = {
    key: QueueProgress()
    for key in ("metadata", "export", "artwork", "episode_export", "thumbnail", "discovery", "probe")
}

# Absolute library totals, separate from the transient scanner queues.
# Only the segment coordinator updates these, after a committed batch.
segment_progress: dict[str, tuple[int, int]] = {}


def advance_segments(kind: str, finished: int) -> None:
    key = f"segment_{kind}"
    if key in segment_progress:
        processed, total = segment_progress[key]
        segment_progress[key] = (min(total, processed + finished), total)


revision = 0
community_revision: int = 0
manual_revision = 0
stream_revision = 0
# Manual jobs may start and finish between two WebSocket snapshots. Bound
# pending markers independently of the size of automatic imports.
_manual: dict[int, tuple[int, float]] = {}


def _mark_manual(item_id: int, job_id: int, seconds: float) -> None:
    _manual.pop(item_id, None)
    if len(_manual) >= 128:
        _manual.pop(next(iter(_manual)))
    _manual[item_id] = (job_id, monotonic() + seconds)


def manual_queued(item_id: int, job_id: int) -> None:
    marker = _manual.get(item_id)
    if marker is None or marker[0] < job_id:
        _mark_manual(item_id, job_id, 300)


def _manual_started(item_id: int, job_id: int) -> None:
    marker = _manual.get(item_id)
    if marker is None or marker[0] == job_id:
        _mark_manual(item_id, job_id, 1.5)


def manual_cancelled(item_id: int, job_id: int | None = None) -> None:
    if job_id is None or _manual.get(item_id, (None,))[0] == job_id:
        _manual.pop(item_id, None)


def playback_changed() -> None:
    """Wake admin dashboards after a committed playback transition."""
    global stream_revision
    stream_revision += 1


def catalogue_changed(*, manual: bool = False) -> None:
    global revision, manual_revision
    revision += 1
    if manual:
        manual_revision = revision


@contextmanager
def track(
    kind: Kind,
    *,
    item_id: int | None = None,
    file_id: int | None = None,
    manual_job: int | None = None,
    queue: str | None = None,
    target: AnalysisTarget | None = None,
) -> Generator[None]:
    if manual_job is not None and item_id is not None:
        _manual_started(item_id, manual_job)
    key = kind, item_id, file_id, target
    _work[key] += 1
    try:
        yield
    finally:
        if queue is not None:
            queues[queue].finish()
        _work[key] -= 1
        if not _work[key]:
            del _work[key]
        if kind not in ("probe", "export", "discovery", "segment_intro", "segment_credits"):
            catalogue_changed(manual=manual_job is not None)


class RunningTask(BaseModel):
    id: str
    label: str
    name_key: str
    count: int
    processed: int | None
    total: int | None
    targets: list[AnalysisTarget] | None = None


class PlaybackTarget(AnalysisTarget):
    id: str
    is_paused: bool
    is_buffering: bool


class ActivitySnapshot(BaseModel):
    community_revision: int = 0
    server_build: ServerBuild | None = None
    tasks: list[RunningTask]
    item_ids: list[int]
    file_ids: list[int]
    revision: int
    manual_revision: int = 0
    streams: tuple[PlaybackTarget, ...] = ()
    stream_count: int = 0
    stream_revision: int = 0


def snapshot(admin: bool) -> ActivitySnapshot:
    tasks: list[RunningTask] = []
    now = monotonic()
    for item in [key for key, (_, deadline) in _manual.items() if deadline <= now]:
        del _manual[item]
    items = set(_manual)
    files: set[int] = set()
    counts: Counter[str] = Counter()
    targets: dict[str, list[AnalysisTarget]] = {}
    for (kind, item_id, file_id, target), count in _work.items():
        if admin and target is not None:
            targets.setdefault(kind, []).append(target)
        counts[kind] += count
        if item_id is not None and kind != "export":
            items.add(item_id)
        if file_id is not None:
            files.add(file_id)
    if admin:
        # Keep the parent visible between batches without counting it as another worker.
        for job_id in running_background_ids():
            counts.setdefault(job_id, 1)
        for state in running_jobs():
            tasks.append(
                RunningTask(
                    id=state.id,
                    name_key=state.name_key,
                    label=state.fallback_name,
                    count=1,
                    processed=state.files_processed,
                    total=state.files_total,
                )
            )
        done: Counter[str] = Counter()
        remaining: Counter[str] = Counter()
        for source, progress in queues.items():
            if progress.remaining:
                group = "export" if source == "episode_export" else source
                done[group] += progress.done
                remaining[group] += progress.remaining
        for kind in sorted(counts.keys() | remaining.keys()):
            count = max(counts[kind], remaining[kind])
            processed, total = segment_progress.get(
                kind, (done[kind], done[kind] + count) if kind in remaining else (None, None)
            )
            # Inline probes are included in scan progress. Deferred probes have their own queue.
            if kind != "probe" or kind in remaining:
                tasks.append(
                    RunningTask(
                        id=kind,
                        label=kind,
                        name_key=f"activity.{kind}",
                        count=count,
                        targets=targets.get(kind),
                        processed=processed,
                        total=total,
                    )
                )
    return ActivitySnapshot(
        community_revision=community_revision,
        server_build=SERVER_BUILD if admin else None,
        stream_revision=stream_revision if admin else 0,
        tasks=tasks,
        item_ids=sorted(items),
        file_ids=sorted(files),
        revision=revision,
        manual_revision=manual_revision,
    )
