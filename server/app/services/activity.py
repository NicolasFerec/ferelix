"""Small, process-local activity snapshots shared by the API and live connections."""

from collections import Counter
from collections.abc import Generator
from contextlib import contextmanager
from time import monotonic
from typing import Literal

from pydantic import BaseModel

from app.services.jobs import running_jobs

Kind = Literal["metadata", "artwork", "thumbnail", "export", "probe", "discovery"]
_work: Counter[tuple[Kind, int | None, int | None]] = Counter()
revision = 0
manual_revision = 0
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


def catalogue_changed(*, manual: bool = False) -> None:
    global revision, manual_revision
    revision += 1
    if manual:
        manual_revision = revision


@contextmanager
def track(
    kind: Kind, *, item_id: int | None = None, file_id: int | None = None, manual_job: int | None = None
) -> Generator[None]:
    if manual_job is not None and item_id is not None:
        _manual_started(item_id, manual_job)
    key = kind, item_id, file_id
    _work[key] += 1
    try:
        yield
    finally:
        _work[key] -= 1
        if not _work[key]:
            del _work[key]
        if kind not in ("probe", "export", "discovery"):
            catalogue_changed(manual=manual_job is not None)


class RunningTask(BaseModel):
    id: str
    label: str
    name_key: str
    count: int
    processed: int | None
    total: int | None


class ActivitySnapshot(BaseModel):
    tasks: list[RunningTask]
    item_ids: list[int]
    file_ids: list[int]
    revision: int
    manual_revision: int = 0


def snapshot(admin: bool) -> ActivitySnapshot:
    tasks: list[RunningTask] = []
    now = monotonic()
    for item in [key for key, (_, deadline) in _manual.items() if deadline <= now]:
        del _manual[item]
    items = set(_manual)
    files: set[int] = set()
    counts: Counter[str] = Counter()
    for (kind, item_id, file_id), count in _work.items():
        counts[kind] += count
        if item_id is not None and kind != "export":
            items.add(item_id)
        if file_id is not None:
            files.add(file_id)
    if admin:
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
        for kind, count in sorted(counts.items()):
            # Probes are already represented by the parent scan's progress.
            if kind != "probe":
                tasks.append(
                    RunningTask(
                        id=kind, label=kind, name_key=f"activity.{kind}", count=count, processed=None, total=None
                    )
                )
    return ActivitySnapshot(
        tasks=tasks, item_ids=sorted(items), file_ids=sorted(files), revision=revision, manual_revision=manual_revision
    )
