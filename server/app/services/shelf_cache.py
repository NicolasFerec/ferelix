"""Bounded cache of ranked title IDs and alphabet counts. Never cache cards or playback state."""

from collections import OrderedDict
from time import monotonic

from sqlalchemy import event
from sqlalchemy.orm import Session

TTL = 30 * 60
MAX_ROWS = 512
_revision = 0
_DIRTY = "ferelix_shelves_changed"
_TABLES = frozenset({
    "library",
    "library_folder",
    "recommendation_row",
    "mediafile",
    "media_item",
    "media_item_file",
    "collection_member",
    "audio_track",
    "video_track",
    "subtitle_track",
})


def revision(session: Session) -> int | None:
    # A hit could otherwise skip the autoflush that a SELECT would have triggered.
    if session.info.get(_DIRTY) or session.new or session.dirty or session.deleted:
        return None
    return _revision


class _Cache[T]:
    def __init__(self, capacity: int):
        self.capacity = capacity
        self.entries: OrderedDict[tuple, tuple[float, T]] = OrderedDict()

    def get(self, key: tuple) -> T | None:
        entry = self.entries.get(key)
        if entry is None:
            return None
        if monotonic() >= entry[0]:
            del self.entries[key]
            return None
        self.entries.move_to_end(key)
        return entry[1]

    def put(self, key: tuple, value: T, generation: int | None) -> None:
        if generation != _revision:
            return
        self.entries[key] = monotonic() + TTL, value
        self.entries.move_to_end(key)
        if len(self.entries) > self.capacity:
            self.entries.popitem(last=False)


# Separate budgets so paging through a large library cannot evict the home rows.
shelves = _Cache[tuple[int, ...]](MAX_ROWS)
pages = _Cache[tuple[int, ...]](256)
members = _Cache[str](128)
alphabets = _Cache[dict[str, int]](128)


@event.listens_for(Session, "before_flush")
def _flush(session, *_):
    if any(
        getattr(obj, "__tablename__", None) in _TABLES
        for group in (session.new, session.dirty, session.deleted)
        for obj in group
    ):
        session.info[_DIRTY] = True


@event.listens_for(Session, "do_orm_execute")
def _bulk(execution):
    if not (execution.is_insert or execution.is_update or execution.is_delete):
        return
    if getattr(getattr(execution.statement, "table", None), "name", None) in _TABLES:
        execution.session.info[_DIRTY] = True


@event.listens_for(Session, "after_transaction_end")
def _finish(session, transaction):
    # Also invalidate on rollback. A transaction that saw its own writes never
    # publishes them, and a concurrent old ranking cannot refill after a commit.
    global _revision
    if transaction.parent is None and session.info.pop(_DIRTY, False):
        _revision += 1
        shelves.entries.clear()
        pages.entries.clear()
        members.entries.clear()
        alphabets.entries.clear()
