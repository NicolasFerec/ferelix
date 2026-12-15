"""Small, process-local activity snapshots shared by the API and live connections."""

from collections import Counter
from collections.abc import Generator
from contextlib import contextmanager
from typing import Literal

from pydantic import BaseModel

from app.services.jobs import running_jobs

Kind = Literal["metadata", "artwork", "thumbnail", "export", "probe", "discovery"]
_work: Counter[tuple[Kind, int | None, int | None]] = Counter()
revision = 0


def catalogue_changed() -> None:
    global revision
    revision += 1


@contextmanager
def track(kind: Kind, *, item_id: int | None = None, file_id: int | None = None) -> Generator[None]:
    key = kind, item_id, file_id
    _work[key] += 1
    try:
        yield
    finally:
        _work[key] -= 1
        if not _work[key]:
            del _work[key]
        if kind not in ("probe", "export", "discovery"):
            catalogue_changed()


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


def snapshot(admin: bool) -> ActivitySnapshot:
    tasks: list[RunningTask] = []
    items: set[int] = set()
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
    return ActivitySnapshot(tasks=tasks, item_ids=sorted(items), file_ids=sorted(files), revision=revision)
