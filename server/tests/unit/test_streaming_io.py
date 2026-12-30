"""Tests for streaming I/O helpers."""

import pytest
from fastapi import HTTPException, status

from app.services.streaming_io import (
    append_media_token_to_playlist,
    first_playlist_segment,
    is_playlist_ready,
    parse_range_header,
)


def test_parse_range_header_full_file_when_missing() -> None:
    assert parse_range_header(None, 1000) == (0, 999, False)


def test_parse_range_header_bounded_range() -> None:
    assert parse_range_header("bytes=100-199", 1000) == (100, 199, True)


def test_parse_range_header_open_ended_range() -> None:
    assert parse_range_header("bytes=900-", 1000) == (900, 999, True)


def test_parse_range_header_suffix_range() -> None:
    assert parse_range_header("bytes=-250", 1000) == (750, 999, True)


@pytest.mark.parametrize(
    "range_header",
    [
        "items=0-10",
        "bytes=900-100",
        "bytes=1000-1001",
        "bytes=0-1,10-11",
        "bytes=-0",
        "bytes=+1-5",
        "bytes=0-1_0",
        "bytes= 1-5",
    ],
)
def test_parse_range_header_rejects_invalid_ranges(range_header: str) -> None:
    with pytest.raises(HTTPException) as exc_info:
        parse_range_header(range_header, 1000)

    assert exc_info.value.status_code == status.HTTP_416_RANGE_NOT_SATISFIABLE
    assert exc_info.value.headers == {"Content-Range": "bytes */1000"}


def test_first_playlist_segment_ignores_tags() -> None:
    content = "#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:6.0,\nsegment_000.ts\n"

    assert first_playlist_segment(content) == "segment_000.ts"


def test_append_media_token_to_playlist_rewrites_relative_segments() -> None:
    content = (
        '#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:6.0,\nsegment_000.ts\n#EXTINF:6.0,\nsegment_001.ts?x=1\n/http.ts\n'
    )

    assert append_media_token_to_playlist(content, "session", "abc.def") == (
        "#EXTM3U\n"
        '#EXT-X-MAP:URI="init.mp4?session_id=session&media_token=abc.def"\n'
        "#EXTINF:6.0,\n"
        "segment_000.ts?session_id=session&media_token=abc.def\n"
        "#EXTINF:6.0,\n"
        "segment_001.ts?x=1&session_id=session&media_token=abc.def\n"
        "/http.ts\n"
    )


@pytest.mark.asyncio
async def test_is_playlist_ready_requires_manifest_and_first_segment(tmp_path) -> None:
    playlist = tmp_path / "playlist.m3u8"
    playlist.write_text("#EXTM3U\n#EXTINF:6.0,\nsegment_000.ts\n")

    assert await is_playlist_ready(playlist) is False

    (tmp_path / "segment_000.ts").write_bytes(b"data")

    assert await is_playlist_ready(playlist) is True


async def test_fmp4_readiness_requires_initialization_segment(tmp_path) -> None:
    playlist = tmp_path / "playlist.m3u8"
    playlist.write_text('#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:6.0,\nsegment_000.m4s\n')
    (tmp_path / "segment_000.m4s").write_bytes(b"media")
    assert await is_playlist_ready(playlist) is False
    (tmp_path / "init.mp4").write_bytes(b"init")
    assert await is_playlist_ready(playlist) is True


async def test_readiness_handles_playlist_deleted_between_exists_and_stat(tmp_path, monkeypatch) -> None:
    from pathlib import Path

    playlist = tmp_path / "playlist.m3u8"
    monkeypatch.setattr(Path, "exists", lambda path: True)
    assert await is_playlist_ready(playlist) is False


@pytest.mark.parametrize("cancelled", [True, False])
async def test_playlist_detection_polls_files_without_polling_sql_each_time(tmp_path, monkeypatch, cancelled):
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    from app.models import TranscodingJob
    from app.models.transcoding import TranscodingJobStatus
    from app.services import streaming_io

    playlist = tmp_path / "list.m3u8"
    job = TranscodingJob(playlist_path=str(playlist), status=TranscodingJobStatus.RUNNING)
    session = AsyncMock()
    ready = AsyncMock(side_effect=[False, False, True])
    monkeypatch.setattr(streaming_io, "is_playlist_ready", ready)

    def sleep(seconds):
        assert seconds <= 0.05
        if cancelled:
            job.status = TranscodingJobStatus.CANCELLED

    monkeypatch.setattr(streaming_io, "asyncio", MagicMock(wraps=asyncio, sleep=AsyncMock(side_effect=sleep)))
    if cancelled:
        with pytest.raises(HTTPException) as error:
            await streaming_io.wait_for_playlist(job, session)
        assert error.value.status_code == 410
    else:
        assert await streaming_io.wait_for_playlist(job, session) == playlist
    assert session.refresh.await_count == 2
    session.commit.assert_awaited_once()
