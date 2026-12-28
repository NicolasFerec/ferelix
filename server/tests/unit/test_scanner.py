"""Unit tests for library scanner change detection."""

import asyncio
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AudioTrack,
    Library,
    MediaFile,
    MediaItem,
    MediaItemFile,
    MediaView,
    MetadataJob,
    PlaybackSession,
    SubtitleTrack,
    UserItemState,
    VideoTrack,
)
from app.services import library_watch, scanner
from app.services.continuation import resume_choices
from app.services.local_trailers import local_trailer_ids
from app.services.scanner import MetadataExtractionError, extract_video_metadata, scan_library_path


def test_ffprobe_color_transfer_is_preserved_for_hdr(tmp_path: Path) -> None:
    with patch("app.services.scanner.background_process.run") as probe:
        probe.return_value.returncode = 0
        probe.return_value.stdout = json.dumps({
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "hevc",
                    "pix_fmt": "yuv420p10le",
                    "color_transfer": "smpte2084",
                    "color_primaries": "bt2020",
                    "color_space": "bt2020nc",
                },
                {
                    "index": 1,
                    "codec_type": "subtitle",
                    "codec_name": "subrip",
                    "disposition": {"hearing_impaired": 1, "comment": 1},
                },
            ],
            "format": {},
        })
        metadata = extract_video_metadata(tmp_path / "movie.mkv")
    assert metadata["video_tracks"][0]["color_transfer"] == "smpte2084"
    assert metadata["subtitle_tracks"][0]["hearing_impaired"]
    assert metadata["subtitle_tracks"][0]["commentary"]


def _write_media_file(path: Path, content: bytes = b"video") -> None:
    path.write_bytes(content)


async def _create_library(db_session: AsyncSession, path: Path) -> Library:
    library = Library(name="Movies", path=str(path), library_type="movie", enabled=True)
    db_session.add(library)
    await db_session.commit()
    await db_session.refresh(library)
    return library


async def _create_media_file(db_session: AsyncSession, file_path: Path, **overrides: object) -> MediaFile:
    file_stat = await asyncio.to_thread(file_path.stat)
    values = {
        "file_path": str(file_path),
        "file_name": file_path.name,
        "file_size": file_stat.st_size,
        "file_extension": file_path.suffix,
        "duration": 120.0,
        "width": 1920,
        "height": 1080,
        "codec": "h264",
        "bitrate": 4_000_000,
        "scanned_at": datetime.now(UTC),
    }
    values.update(overrides)
    media_file = MediaFile(**values)
    db_session.add(media_file)
    await db_session.commit()
    await db_session.refresh(media_file)
    return media_file


@pytest.mark.asyncio
async def test_scan_skips_metadata_and_thumbnail_for_unchanged_existing_file(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    media_path = tmp_path / "movie.mkv"
    _write_media_file(media_path)
    library = await _create_library(db_session, tmp_path)
    media_file = await _create_media_file(db_session, media_path)

    with (
        patch("app.services.scanner.extract_video_metadata") as extract_metadata,
        patch("app.services.thumbnails.generate_video_thumbnail") as generate_thumbnail,
    ):
        stats = await scan_library_path(db_session, library)

    await db_session.refresh(media_file)

    assert stats == {"new": 0, "updated": 0, "deleted": 0, "restored": 0, "cancelled": False, "failed": 0}
    extract_metadata.assert_not_called()
    generate_thumbnail.assert_not_called()
    assert media_file.file_modified_at is not None


@pytest.mark.asyncio
async def test_scan_reextracts_metadata_and_invalidates_thumbnail_for_changed_file(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    media_path = tmp_path / "movie.mkv"
    _write_media_file(media_path)
    library = await _create_library(db_session, tmp_path)
    media_file = await _create_media_file(
        db_session,
        media_path,
        file_size=1,
        file_modified_at=datetime.fromtimestamp(1, UTC).replace(tzinfo=None),
        thumbnail_path=str(tmp_path / "old.jpg"),
    )
    metadata = {
        "duration": 240.0,
        "width": 3840,
        "height": 2160,
        "codec": "hevc",
        "bitrate": 8_000_000,
        "video_tracks": [],
        "audio_tracks": [],
        "subtitle_tracks": [],
    }

    with (
        patch("app.services.scanner.extract_video_metadata", return_value=metadata) as extract_metadata,
        patch(
            "app.services.thumbnails.generate_video_thumbnail", return_value=str(tmp_path / "new.jpg")
        ) as generate_thumbnail,
    ):
        stats = await scan_library_path(db_session, library)

    await db_session.refresh(media_file)

    assert stats["updated"] == 1
    extract_metadata.assert_called_once_with(media_path)
    generate_thumbnail.assert_not_called()
    assert media_file.file_size == media_path.stat().st_size
    assert media_file.duration == pytest.approx(240.0)
    assert media_file.width == 3840
    assert media_file.height == 2160
    assert media_file.codec == "hevc"
    assert media_file.bitrate == 8_000_000
    assert media_file.thumbnail_path is None


@pytest.mark.asyncio
async def test_scan_processes_existing_file_without_metadata(db_session: AsyncSession, tmp_path: Path) -> None:
    media_path = tmp_path / "movie.mkv"
    _write_media_file(media_path)
    library = await _create_library(db_session, tmp_path)
    media_file = await _create_media_file(
        db_session,
        media_path,
        duration=None,
        width=None,
        height=None,
        codec=None,
        bitrate=None,
    )
    metadata = {
        "duration": 90.0,
        "width": 1280,
        "height": 720,
        "codec": "h264",
        "bitrate": 2_000_000,
        "video_tracks": [],
        "audio_tracks": [],
        "subtitle_tracks": [],
    }

    with (
        patch("app.services.scanner.extract_video_metadata", return_value=metadata) as extract_metadata,
        patch("app.services.thumbnails.generate_video_thumbnail", return_value=None) as generate_thumbnail,
    ):
        stats = await scan_library_path(db_session, library)

    await db_session.refresh(media_file)

    assert stats["updated"] == 1
    extract_metadata.assert_called_once_with(media_path)
    generate_thumbnail.assert_not_called()
    assert media_file.duration == pytest.approx(90.0)


@pytest.mark.parametrize(
    ("returncode", "stdout", "error"),
    [(1, "", "exited"), (0, "invalid json", "invalid JSON"), (0, '{"streams": []}', "no video")],
)
def test_probe_failure_is_explicit(tmp_path: Path, returncode: int, stdout: str, error: str) -> None:
    with patch("app.services.scanner.background_process.run") as probe:
        probe.return_value.returncode = returncode
        probe.return_value.stdout = stdout
        with pytest.raises(MetadataExtractionError, match=error):
            extract_video_metadata(tmp_path / "movie.mkv")


def test_probe_timeout_is_explicit(tmp_path: Path) -> None:
    with (
        patch("app.services.scanner.background_process.run", side_effect=subprocess.TimeoutExpired("ffprobe", 30)),
        pytest.raises(MetadataExtractionError, match="timed out"),
    ):
        extract_video_metadata(tmp_path / "movie.mkv")


@pytest.mark.asyncio
async def test_failed_rescan_keeps_tracks_and_retries(db_session: AsyncSession, tmp_path: Path) -> None:
    media_path = tmp_path / "movie.mkv"
    _write_media_file(media_path)
    library = await _create_library(db_session, tmp_path)
    media_file = await _create_media_file(db_session, media_path, file_size=1, thumbnail_path="known-good.jpg")
    video = VideoTrack(media_file_id=media_file.id, stream_index=0, codec="h264")
    audio = AudioTrack(media_file_id=media_file.id, stream_index=1, codec="aac")
    db_session.add_all([video, audio])
    await db_session.commit()
    await db_session.refresh(media_file)
    scanned_at = media_file.scanned_at
    with (
        patch("app.services.scanner.extract_video_metadata", side_effect=MetadataExtractionError("temporary failure")),
        patch("app.services.thumbnails.generate_video_thumbnail") as thumbnail,
    ):
        stats = await scan_library_path(db_session, library)
    await db_session.refresh(media_file)
    assert stats["failed"] == 1
    assert stats["updated"] == 0
    assert media_file.duration == pytest.approx(120.0)
    assert media_file.file_size == 1
    assert media_file.thumbnail_path == "known-good.jpg"
    assert media_file.scanned_at == scanned_at
    assert media_file.scan_error == "temporary failure"
    assert media_file.last_scan_attempt_at is not None
    assert await db_session.scalar(select(VideoTrack.id).where(VideoTrack.media_file_id == media_file.id)) == video.id
    assert await db_session.scalar(select(AudioTrack.id).where(AudioTrack.media_file_id == media_file.id)) == audio.id
    thumbnail.assert_not_called()
    metadata = {"duration": 240, "video_tracks": [{"stream_index": 0, "codec": "hevc"}]}
    with (
        patch("app.services.scanner.extract_video_metadata", return_value=metadata),
        patch("app.services.thumbnails.generate_video_thumbnail", return_value=None),
    ):
        retried = await scan_library_path(db_session, library)
    await db_session.refresh(media_file)
    assert retried["updated"] == 1
    assert retried["failed"] == 0
    assert media_file.duration == 240
    assert media_file.scan_error is None


@pytest.mark.asyncio
async def test_failed_new_file_is_diagnosable_and_other_files_continue(
    db_session: AsyncSession, tmp_path: Path
) -> None:
    _write_media_file(tmp_path / "bad.mkv")
    _write_media_file(tmp_path / "good.mkv")
    library = await _create_library(db_session, tmp_path)

    def probe(path: Path) -> dict:
        if path.name == "bad.mkv":
            raise MetadataExtractionError("unreadable")
        return {"duration": 120, "video_tracks": [{"stream_index": 0, "codec": "h264"}]}

    with (
        patch("app.services.scanner.extract_video_metadata", side_effect=probe),
        patch("app.services.thumbnails.generate_video_thumbnail", return_value=None),
    ):
        stats = await scan_library_path(db_session, library)
    assert stats["failed"] == 1
    assert stats["new"] == 1
    failed = await db_session.scalar(select(MediaFile).where(MediaFile.file_name == "bad.mkv"))
    assert failed is not None
    assert failed.scan_error == "unreadable"
    assert failed.last_scan_attempt_at is not None
    assert failed.duration is None


async def test_batch_scan_preserves_scan_time_and_skips_track_reads(db_session, tmp_path, monkeypatch):
    from sqlalchemy import event

    from app.services import scanner

    library = await _create_library(db_session, tmp_path)
    for n in range(52):
        (tmp_path / f"{n}.mkv").touch()
    queries = []

    def record(conn, cursor, statement, *args):
        queries.append(statement.lower())

    event.listen(db_session.bind.sync_engine, "before_cursor_execute", record)
    monkeypatch.setattr(
        scanner, "extract_video_metadata", lambda _: {"duration": 10, "video_tracks": [{"codec": "hevc"}]}
    )
    try:
        assert (await scan_library_path(db_session, library))["new"] == 52
        assert not any("track" in q for q in queries if q.startswith("select"))
        before = await db_session.scalar(select(MediaFile.scanned_at).order_by(MediaFile.id))
        assert library.last_scan_at is not None
        queries.clear()
        assert (await scan_library_path(db_session, library))["updated"] == 0
        assert not any(q.startswith("update mediafile") for q in queries)
        assert before == await db_session.scalar(select(MediaFile.scanned_at).order_by(MediaFile.id))
    finally:
        event.remove(db_session.bind.sync_engine, "before_cursor_execute", record)


def test_ffprobe_ignores_cover_art_and_keeps_absolute_track_indices(tmp_path: Path) -> None:
    cover = {"index": 0, "codec_type": "video", "codec_name": "mjpeg", "disposition": {"attached_pic": 1}}
    with patch("app.services.scanner.background_process.run") as probe:
        probe.return_value.returncode = 0
        probe.return_value.stdout = json.dumps({"streams": [cover]})
        with pytest.raises(MetadataExtractionError):
            extract_video_metadata(tmp_path / "album.mp4")
        probe.return_value.stdout = json.dumps({
            "streams": [
                cover,
                {"index": 2, "codec_type": "video", "codec_name": "h264"},
                {"index": 3, "codec_type": "video", "codec_name": "hevc", "disposition": {"default": 1}},
            ]
        })
        metadata = extract_video_metadata(tmp_path / "movie.mp4")
        assert metadata["codec"] == "hevc"
        assert [track["stream_index"] for track in metadata["video_tracks"]] == [2, 3]


@pytest.mark.parametrize("days", [0, -1, 7])
async def test_scan_retries_only_still_unmatched_movies_once(db_session, tmp_path, days):
    library = await _create_library(db_session, tmp_path)
    library.metadata_refresh_days = days
    nested = await _create_library(db_session, tmp_path / "nested")
    items = {}
    for name in (
        "Show.S01E01",
        "ready",
        "locked",
        "identity_locked",
        "detached",
        "pending",
        "running",
        "missing",
        "nested",
        "identified",
    ):
        path = (tmp_path / "nested" if name == "nested" else tmp_path) / f"{name}.mkv"
        path.parent.mkdir(exist_ok=True)
        _write_media_file(path)
        file = await _create_media_file(db_session, path)
        if name == "missing":
            path.unlink()
        item = MediaItem(
            kind="movie",
            title=name,
            metadata_library_id=nested.id if name == "nested" else library.id,
            locked=name == "locked",
            locked_fields=["provider_ids"] if name == "identity_locked" else [],
            provider_data={"detached": name == "detached"},
            provider_ids={"tmdb": "1"} if name == "identified" else {},
            metadata_status="ready" if name == "ready" else "needs_identification",
        )
        items[name] = item
        db_session.add(item)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
        if name in {"pending", "running", "Show.S01E01"}:
            db_session.add(
                MetadataJob(
                    item_id=item.id, generation=0, status="needs_identification" if name == "Show.S01E01" else name
                )
            )
    await db_session.commit()
    target = items["Show.S01E01"]
    for generation in (1, 2):
        await scan_library_path(db_session, library)
        await scan_library_path(db_session, library)
        jobs = list(
            await db_session.scalars(
                select(MetadataJob).where(MetadataJob.generation > 0, MetadataJob.status == "pending")
            )
        )
        assert [(job.item_id, job.generation, job.manual) for job in jobs] == [(target.id, generation, False)]
        await db_session.refresh(target)
        assert target.kind == "movie" and target.metadata_status == "pending"
        jobs[0].status = target.metadata_status = "needs_identification"
        await db_session.commit()


async def test_scan_retries_unmatched_series_once_for_multiple_episode_files(db_session, tmp_path):
    library = await _create_library(db_session, tmp_path)
    library.library_type = "tv_show"
    series = MediaItem(
        kind="series", metadata_library_id=library.id, title="Show", metadata_status="needs_identification"
    )
    db_session.add(series)
    for n in (1, 2):
        path = tmp_path / f"Show.S01E0{n}.mkv"
        _write_media_file(path)
        file = await _create_media_file(db_session, path)
        episode = MediaItem(
            kind="episode", series_id=series.id, metadata_library_id=library.id, metadata_status="needs_identification"
        )
        db_session.add(episode)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=episode.id, media_file_id=file.id))
    await db_session.commit()
    await scan_library_path(db_session, library)
    assert list(await db_session.scalars(select(MetadataJob.item_id))) == [series.id]


async def test_scan_respects_a_detach_during_discovery_and_incomplete_walk(db_session, tmp_path):
    library = await _create_library(db_session, tmp_path)
    path = tmp_path / "Unmatched.mkv"
    _write_media_file(path)
    file = await _create_media_file(db_session, path)
    item = MediaItem(
        kind="movie", metadata_library_id=library.id, title="Unmatched", metadata_status="needs_identification"
    )
    db_session.add(item)
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
    await db_session.commit()
    with patch("app.services.scanner._collect_video_files", return_value=None):
        assert (await scan_library_path(db_session, library))["cancelled"]
    assert await db_session.scalar(select(MetadataJob.id)) is None

    async def detach(*args, **kwargs):
        item.provider_data = {"detached": True}
        await db_session.commit()

    with patch("app.services.scanner._scan_batch", side_effect=detach):
        await scan_library_path(db_session, library)
    assert await db_session.scalar(select(MetadataJob.id)) is None


@pytest.mark.asyncio
async def test_watch_movie_rename_keeps_local_trailers(db_session: AsyncSession, tmp_path: Path) -> None:
    library = await _create_library(db_session, tmp_path)
    folder = tmp_path / "Film"
    (folder / "Trailers").mkdir(parents=True)
    source = folder / "Movie.mkv"
    _write_media_file(source)
    info = source.stat()
    movie = await _create_media_file(
        db_session, source, file_identity=scanner.file_identity(info), file_modified_at=scanner._file_modified_at(info)
    )
    trailers = []
    for path in (folder / "trailer.mp4", folder / "Trailers" / "Preview.mkv"):
        _write_media_file(path)
        trailer = await _create_media_file(db_session, path, trailer_for=str(source))
        trailers.append(trailer.id)

    target = source.rename(folder / "Movie (2026).mkv")
    await library_watch._reconcile(db_session, library, {source: None, target: target.stat()}, tmp_path)

    await db_session.refresh(movie)
    assert movie.file_path == str(target)
    assert set(await local_trailer_ids(db_session, MediaItem(kind="movie"), [movie.id])) == set(trailers)


async def test_scan_rebuilds_orphan_movies_as_six_series(
    db_session: AsyncSession, tmp_path: Path, test_user, client, admin_auth_headers
) -> None:
    old = await _create_library(db_session, tmp_path)
    root = tmp_path / "série"
    files, movies = [], []
    for i in range(536):
        folder = root / f"Show {i % 6}" / f"Season {i // 60 + 1}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"Show {i % 6} S{i // 60 + 1:02d}E{i // 6 % 10 + 1:02d}.mkv"
        _write_media_file(path)
        files.append(
            MediaFile(file_path=str(path), file_name=path.name, file_size=5, file_extension=".mkv", duration=1800)
        )
        movies.append(MediaItem(kind="movie", title=path.stem, metadata_library_id=old.id))
    db_session.add_all(files + movies)
    await db_session.flush()
    db_session.add_all([MediaItemFile(item_id=m.id, media_file_id=f.id) for m, f in zip(movies, files, strict=True)])
    db_session.add(MediaView(user_id=test_user.id, media_file_id=files[0].id, position_seconds=375, resume_active=True))
    db_session.add(UserItemState(user_id=test_user.id, item_id=movies[1].id, watched=True, state_revision=3))
    tv = Library(name="Séries", path=str(root), library_type="tv_show")
    db_session.add(tv)
    await db_session.commit()
    await db_session.delete(old)
    await db_session.commit()

    links = (
        select(MediaItemFile.media_file_id, MediaItem.id)
        .join(MediaItem, MediaItem.id == MediaItemFile.item_id)
        .where(MediaItem.kind == "episode", MediaItem.metadata_library_id == tv.id)
    )
    with patch("app.services.scanner.extract_video_metadata") as probe:
        await scan_library_path(db_session, tv)
        episodes = dict((await db_session.execute(links)).tuples().all())
        assert len(set(episodes.values())) == len(episodes) == 536
        assert set(episodes) == {file.id for file in files}
        await scan_library_path(db_session, tv)
        assert dict((await db_session.execute(links)).tuples().all()) == episodes
        probe.assert_not_called()
    assert await db_session.scalar(select(func.count()).select_from(MediaItemFile)) == 536
    series = list(
        await db_session.scalars(
            select(MediaItem.id).where(MediaItem.kind == "series", MediaItem.metadata_library_id == tv.id)
        )
    )
    assert len(series) == 6
    assert set(await db_session.scalars(select(MetadataJob.item_id))) == set(series)
    state = await db_session.get(UserItemState, (test_user.id, episodes[files[1].id]))
    assert state and state.watched and state.state_revision == 3
    view = await db_session.scalar(select(MediaView).where(MediaView.media_file_id == files[0].id))
    assert view and view.resume_active and view.position_seconds == 375
    first = await db_session.get(MediaItem, episodes[files[0].id])
    assert first and first.series_id
    (resume,) = await resume_choices(db_session, test_user.id)
    assert (resume.item_id, resume.position_seconds) == (first.id, 375)
    response = await client.get("/api/v1/items", params={"library_id": tv.id}, headers=admin_auth_headers)
    assert response.status_code == 200
    assert {item["id"] for item in response.json()} == set(series)
    listing = await client.get("/api/v1/dashboard/libraries", headers=admin_auth_headers)
    assert listing.json()[0]["title_count"] == 6


async def test_scan_only_reclaims_safe_orphans_in_the_current_tv_root(
    db_session: AsyncSession, tmp_path: Path, test_user
) -> None:
    tv = Library(name="Shows", path=str(tmp_path), library_type="tv_show")
    nested = await _create_library(db_session, tmp_path / "nested")
    db_session.add(tv)
    await db_session.commit()
    playback = None
    entries = {}
    for name in ("active", "locked", "nested", "owned", "ambiguous", "ready"):
        folder = tmp_path / name
        folder.mkdir()
        path = folder / "Show.S01E01.mkv"
        _write_media_file(path)
        file = await _create_media_file(db_session, path)
        movie = MediaItem(
            kind="movie", locked=name == "locked", metadata_library_id=nested.id if name == "owned" else None
        )
        db_session.add(movie)
        await db_session.flush()
        db_session.add(MediaItemFile(media_file_id=file.id, item_id=movie.id))
        entries[name] = movie.id, file.id
        if name == "active":
            playback = PlaybackSession(user_id=test_user.id, media_file_id=file.id, item_id=movie.id)
            db_session.add(playback)
        if name == "ambiguous":
            other = MediaItem(kind="episode", metadata_library_id=tv.id)
            db_session.add(other)
            await db_session.flush()
            db_session.add(MediaItemFile(media_file_id=file.id, item_id=other.id))
    await db_session.commit()
    await scan_library_path(db_session, tv)
    for name, key in entries.items():
        assert (await db_session.get(MediaItemFile, key) is None) == (name == "ready")
    assert playback is not None
    playback.status = "ended"
    await db_session.commit()
    await scan_library_path(db_session, tv)
    assert await db_session.get(MediaItemFile, entries["active"]) is None


async def test_recovery_keeps_shared_movie_state_ambiguous_across_scans(db_session, tmp_path, test_user):
    library = Library(name="Shows", path=str(tmp_path), library_type="tv_show")
    movie = MediaItem(kind="movie", provider_data={"year": 2001})
    db_session.add_all([library, movie])
    await db_session.flush()
    db_session.add(UserItemState(user_id=test_user.id, item_id=movie.id, watched=True, state_revision=1))
    files = []
    for number in (1, 2):
        path = tmp_path / f"Show.S01E0{number}.mkv"
        _write_media_file(path)
        file = await _create_media_file(db_session, path)
        db_session.add(MediaItemFile(media_file_id=file.id, item_id=movie.id))
        files.append(file)
    session = PlaybackSession(user_id=test_user.id, media_file_id=files[1].id, item_id=movie.id)
    db_session.add(session)
    await db_session.commit()
    await scan_library_path(db_session, library)
    assert list(
        await db_session.scalars(select(MediaItemFile.media_file_id).where(MediaItemFile.item_id == movie.id))
    ) == [files[1].id]
    session.status = "ended"
    await db_session.commit()
    await scan_library_path(db_session, library)
    assert (
        await db_session.scalar(
            select(func.count()).select_from(MediaItemFile).where(MediaItemFile.item_id == movie.id)
        )
        == 0
    )
    assert await db_session.scalar(select(func.count()).select_from(MediaItem).where(MediaItem.kind == "episode")) == 2
    assert list(await db_session.scalars(select(UserItemState.item_id).where(UserItemState.watched))) == [movie.id]
    assert movie.provider_data["year"] == 2001


async def test_recovery_waits_for_media_access_lease_after_dashboard_timeout(db_session, tmp_path, test_user):
    library = Library(name="Shows", path=str(tmp_path), library_type="tv_show")
    movie = MediaItem(kind="movie")
    db_session.add_all([library, movie])
    path = tmp_path / "Show.S01E01.mkv"
    _write_media_file(path)
    file = await _create_media_file(db_session, path)
    db_session.add(MediaItemFile(media_file_id=file.id, item_id=movie.id))
    now = datetime.now(UTC).replace(tzinfo=None)
    playback = PlaybackSession(
        user_id=test_user.id, media_file_id=file.id, item_id=movie.id, last_heartbeat_at=now - timedelta(minutes=5)
    )
    db_session.add(playback)
    await db_session.commit()
    await scan_library_path(db_session, library)
    assert await db_session.get(MediaItemFile, (movie.id, file.id)) is not None
    playback.last_heartbeat_at = now - timedelta(minutes=11)
    await db_session.commit()
    await scan_library_path(db_session, library)
    assert await db_session.get(MediaItemFile, (movie.id, file.id)) is None


async def test_unknown_codecs_keep_tracks_and_finish_scan(db_session, tmp_path):
    library = await _create_library(db_session, tmp_path)
    _write_media_file(tmp_path / "movie.mkv")
    with patch("app.services.scanner.background_process.run") as probe:
        probe.return_value.returncode = 0
        probe.return_value.stdout = json.dumps({
            "streams": [
                {"index": 0, "codec_type": "video", "codec_name": None},
                {"index": 1, "codec_type": "audio", "codec_name": " "},
                {
                    "index": 2,
                    "codec_type": "subtitle",
                    "tags": {"language": "fre", "title": "FR Full SDH [WebVTT]"},
                    "disposition": {"hearing_impaired": 1},
                },
            ]
        })
        stats = await scan_library_path(db_session, library)
    assert stats["new"] == 1 and stats["failed"] == 0
    for track in (VideoTrack, AudioTrack, SubtitleTrack):
        assert await db_session.scalar(select(track.codec)) == "unknown"
    sub = await db_session.scalar(select(SubtitleTrack))
    assert sub.stream_index == 2 and sub.language == "fre" and sub.hearing_impaired


@pytest.mark.parametrize("existing", [True, False])
async def test_rejected_track_isolated_and_retried(db_session, tmp_path, existing, client, admin_auth_headers):
    library = await _create_library(db_session, tmp_path)
    bad = tmp_path / "bad.mkv"
    _write_media_file(bad)
    if existing:
        row = await _create_media_file(db_session, bad, file_size=1, thumbnail_path="old.jpg")
        db_session.add(AudioTrack(media_file_id=row.id, stream_index=1, codec="aac"))
        await db_session.commit()
    for i in range(32):
        _write_media_file(tmp_path / f"{i}.mkv")

    def probe(path):
        return {"duration": 240, "subtitle_tracks": [{"stream_index": None if path == bad else 2, "codec": "subrip"}]}

    with patch("app.services.scanner.extract_video_metadata", side_effect=probe):
        stats = await scan_library_path(db_session, library)
    assert stats["failed"] == 1 and stats["new"] == 32 and stats["updated"] == 0
    assert await db_session.scalar(select(func.count()).select_from(SubtitleTrack)) == 32
    failed = await db_session.scalar(select(MediaFile).where(MediaFile.file_name == "bad.mkv"))
    assert "subtitle_track.stream_index" in failed.scan_error
    if existing:
        assert failed.duration == 120 and failed.thumbnail_path == "old.jpg"
        assert await db_session.scalar(select(AudioTrack.codec)) == "aac"
    response = await client.get("/api/v1/dashboard/libraries", headers=admin_auth_headers)
    assert response.json()[0]["scan_error_count"] == 1
    assert response.json()[0]["scan_issues"][0]["path"] == str(bad)
    with patch("app.services.scanner.extract_video_metadata", return_value=probe(tmp_path / "good.mkv")) as retry:
        stats = await scan_library_path(db_session, library)
    retry.assert_called_once_with(bad)
    assert stats["failed"] == 0 and failed.scan_error is None and failed.duration == 240
    assert await db_session.scalar(select(func.count()).select_from(SubtitleTrack)) == 33
    response = await client.get("/api/v1/dashboard/libraries", headers=admin_auth_headers)
    assert response.json()[0]["scan_error_count"] == 0


def test_television_hdr_side_data(tmp_path: Path) -> None:
    with patch("app.services.scanner.background_process.run") as probe:
        probe.return_value.returncode = 0
        probe.return_value.stdout = json.dumps({
            "streams": [
                {
                    "index": 0,
                    "codec_type": "video",
                    "codec_name": "hevc",
                    "pix_fmt": "yuv420p10le",
                    "side_data_list": [
                        {
                            "side_data_type": "DOVI configuration record",
                            "dv_profile": 8,
                            "dv_bl_signal_compatibility_id": 1,
                        },
                        {"side_data_type": "HDR Dynamic Metadata SMPTE2094-40 (HDR10+)"},
                    ],
                }
            ]
        })
        track = extract_video_metadata(tmp_path / "movie.mkv")["video_tracks"][0]
    assert (track["dv_profile"], track["dv_compatibility"], track["hdr10_plus"]) == (8, 1, True)


@pytest.mark.parametrize(
    ("codec", "profile", "tags"),
    [
        ("truehd", "Dolby TrueHD + Dolby Atmos", ["Dolby Atmos"]),
        ("eac3", "Dolby Digital Plus + Dolby Atmos", ["Dolby Atmos"]),
        ("truehd", None, []),
        ("eac3", "", []),
        ("dts", "DTS-HD MA + DTS:X", ["DTS:X"]),
        ("dts", "DTS-HD MA + DTS:X IMAX", ["DTS:X IMAX"]),
        ("dts", "DTS-HD MA", ["DTS-HD MA"]),
        ("aac", "LC", []),
    ],
)
def test_audio_technologies_require_profile(codec, profile, tags):
    assert AudioTrack(codec=codec, profile=profile, title="Atmos DTS:X", channels=8).technologies == tags


@pytest.mark.parametrize(
    ("fields", "tags"),
    [
        ({"dv_profile": 5, "color_transfer": "smpte2084"}, ["Dolby Vision"]),
        ({"codec_tag": "dvh1", "hdr10_plus": True}, ["Dolby Vision", "HDR10+"]),
        ({"color_transfer": "arib-std-b67"}, ["HLG"]),
        ({"bit_depth": 10, "color_primaries": "bt2020"}, []),
        ({"bit_depth": 10, "color_primaries": "bt2020", "color_transfer": "smpte2084"}, ["HDR10"]),
        ({"color_transfer": "smpte2084"}, ["HDR"]),
    ],
)
def test_video_technologies(fields, tags):
    assert VideoTrack(**fields).technologies == tags


@pytest.mark.asyncio
async def test_scan_backfills_immersive_profiles_once(db_session, tmp_path):
    from app.models.media_file import AudioTrackSchema, VideoTrackSchema

    path = tmp_path / "film.mkv"
    _write_media_file(path)
    library = await _create_library(db_session, tmp_path)
    file = await _create_media_file(db_session, path)
    db_session.add(AudioTrack(media_file_id=file.id, stream_index=1, codec="eac3"))
    await db_session.commit()
    with patch("app.services.scanner.background_process.run") as probe:
        probe.return_value.returncode = 0
        probe.return_value.stdout = json.dumps({
            "format": {"duration": "120"},
            "streams": [
                {
                    "codec_type": "video",
                    "index": 0,
                    "codec_name": "hevc",
                    "width": 1920,
                    "height": 1080,
                    "side_data_list": [
                        {"dv_profile": 8},
                        {"side_data_type": "HDR Dynamic Metadata SMPTE2094-40 (HDR10+)"},
                    ],
                },
                {
                    "codec_type": "audio",
                    "index": 1,
                    "codec_name": "eac3",
                    "profile": "Dolby Digital Plus + Dolby Atmos",
                },
                {"codec_type": "audio", "index": 2, "codec_name": "truehd"},
            ],
        })
        metadata = extract_video_metadata(path)
    with patch("app.services.scanner.extract_video_metadata", return_value=metadata) as extract:
        await scan_library_path(db_session, library)
        await scan_library_path(db_session, library)
        extract.assert_called_once()
    audio = list(await db_session.scalars(select(AudioTrack).order_by(AudioTrack.stream_index)))
    assert [AudioTrackSchema.model_validate(track).technologies for track in audio] == [["Dolby Atmos"], []]
    video = await db_session.scalar(select(VideoTrack))
    assert VideoTrackSchema.model_validate(video).technologies == ["Dolby Vision", "HDR10+"]
