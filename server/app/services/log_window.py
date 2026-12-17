"""Bounded, bidirectional access to the server's rotating log files."""

import os
from collections.abc import Iterator
from contextlib import ExitStack
from typing import BinaryIO

from pydantic import BaseModel, Field

from app.services.logging_config import (
    LogLineSchema,
    _matches_filters,
    _schema_for_line,
    get_log_path,
    log_files_oldest_first,
)

BLOCK = 65536
CURSOR = r"^[0-9]{1,24}:[0-9]{1,18}:[0-9]{1,18}$"


class LogWindowQuery(BaseModel):
    cursor: str | None = Field(default=None, pattern=CURSOR)
    forward: bool = False
    search: str = Field(default="", max_length=256)
    levels: set[str] | None = None
    channels: set[str] | None = None
    limit: int = Field(default=250, ge=1, le=500)


class WindowLine(LogLineSchema):
    before: str
    after: str


class LogWindow(BaseModel):
    lines: list[WindowLine]
    more: bool
    end: str | None
    path: str
    expired: bool = False


def _backwards(file: BinaryIO, end: int) -> Iterator[tuple[int, bytes]]:
    # Keep incomplete UTF-8 lines as bytes across block boundaries.
    carry = b""
    while end:
        start = max(0, end - BLOCK)
        file.seek(start)
        data = file.read(end - start) + carry
        end = start
        right = len(data)
        while right:
            left = data.rfind(b"\n", 0, right - 1) + 1
            if left == 0 and start:
                break
            yield start + left, data[left:right]
            right = left
        carry = data[:right]


def _forwards(file: BinaryIO, offset: int, size: int) -> Iterator[tuple[int, bytes]]:
    file.seek(offset)
    while offset < size and (data := file.readline(size - offset)):
        yield offset, data
        offset += len(data)


def _count(file: BinaryIO, size: int) -> int:
    count = 0
    while size and (data := file.read(min(size, BLOCK))):
        count += data.count(b"\n")
        size -= len(data)
        if not size and not data.endswith(b"\n"):
            count += 1
    return count


def read_window(query: LogWindowQuery) -> LogWindow:
    """Cursor identifies a file by inode and a boundary by byte offset and line count."""
    path = get_log_path()
    result = LogWindow(lines=[], more=False, end=None, path=str(path))
    terms = query.search.casefold().split()
    with ExitStack() as stack:
        files = []
        for name in log_files_oldest_first(path):
            file = stack.enter_context(name.open("rb"))
            stat = os.fstat(file.fileno())
            files.append((stat.st_ino, file, stat.st_size))
        if not files:
            result.expired = bool(query.cursor)
            return result
        if query.cursor:
            inode, offset, number = map(int, query.cursor.split(":"))
            index = next((i for i, (key, _, _) in enumerate(files) if key == inode), -1)
            if index < 0 or offset > files[index][2]:
                result.expired = True
                return result
        else:
            index = len(files) - 1
            inode, _, offset = files[index]
            number = sum(_count(file, size) for _, file, size in files)
        result.end = f"{inode}:{offset}:{number}"
        forward = query.forward and bool(query.cursor)
        indices = range(index, len(files)) if forward else range(index, -1, -1)
        for i in indices:
            key, file, size = files[i]
            rows = (
                _forwards(file, offset if i == index else 0, size)
                if forward
                else _backwards(file, offset if i == index else size)
            )
            for start, raw in rows:
                line_number = number + 1 if forward else number
                number += 1 if forward else -1
                text = raw.rstrip(b"\r\n").decode("utf-8", errors="replace")
                if terms:
                    folded = text.casefold()
                    if not all(term in folded for term in terms):
                        continue
                entry = _schema_for_line(line_number, text)
                if not _matches_filters(entry, levels=query.levels, channels=query.channels):
                    continue
                if len(result.lines) == query.limit:
                    result.more = True
                    break
                result.lines.append(
                    WindowLine(
                        **entry.model_dump(),
                        before=f"{key}:{start}:{line_number - 1}",
                        after=f"{key}:{start + len(raw)}:{line_number}",
                    )
                )
            if result.more:
                break
            if forward:
                result.end = f"{key}:{size}:{number}"
        if not forward:
            result.lines.reverse()
        elif result.more:
            result.end = result.lines[-1].after
    return result
