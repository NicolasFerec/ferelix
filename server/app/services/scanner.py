"""Media library scanner service."""

import asyncio
import json
import logging
import os
import subprocess
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from itertools import batched
from pathlib import Path

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker
from app.models import AudioTrack, Library, MediaFile, SubtitleTrack, VideoTrack
from app.services import activity, background_process
from app.services.item_discovery import index_new_files, recover_absolute_numbers, recover_orphan_movies
from app.services.jobs import is_cancellation_requested, mark_job_cancelled, update_job_progress
from app.services.library_paths import library_file_filter
from app.services.local_trailers import trailer_targets
from app.services.metadata.queue import enqueue_scan_retries, unmatched_before_scan
from app.services.scan_workers import BACKGROUND_PREFIX, indexing, video_budget

logger = logging.getLogger(__name__)

# Supported video file extensions
VIDEO_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".flv", ".wmv", ".ts", ".m2ts"}

# The scheduler runs in one server process. Coalesce requests for the same library
# while allowing independent libraries to scan concurrently.
_RUNNING_LIBRARY_SCANS: dict[int, str | None] = {}
_active_roots: set[Path] = set()
_roots_changed = asyncio.Condition()


class MetadataExtractionError(RuntimeError):
    """The probe failed; its output must never replace a known-good snapshot."""


def _parse_fps(r_frame_rate: str | None) -> float | None:
    """Parse frame rate from ffprobe format (e.g., '30/1' or '30000/1001')."""
    if not r_frame_rate or "/" not in str(r_frame_rate):
        return None
    try:
        parts = str(r_frame_rate).split("/")
        if len(parts) == 2:
            numerator = float(parts[0])
            denominator = float(parts[1])
            if denominator != 0:
                return numerator / denominator
    except ValueError, ZeroDivisionError:
        pass
    return None


def _parse_hdr_metadata(side_data_list: list) -> dict:
    """Parse HDR metadata from ffprobe side data."""
    hdr_info = {}

    for side_data in side_data_list:
        side_type = side_data.get("side_data_type")

        # Mastering Display Color Volume
        if side_type == "Mastering display metadata":
            if "max_luminance" in side_data:
                # Convert from rational format "10000000/10000" to int
                max_lum = side_data["max_luminance"]
                if "/" in str(max_lum):
                    num, den = map(float, str(max_lum).split("/"))
                    hdr_info["max_luminance"] = int(num / den) if den != 0 else None
                else:
                    hdr_info["max_luminance"] = int(float(max_lum))

            if "min_luminance" in side_data:
                min_lum = side_data["min_luminance"]
                if "/" in str(min_lum):
                    num, den = map(float, str(min_lum).split("/"))
                    hdr_info["min_luminance"] = num / den if den != 0 else None
                else:
                    hdr_info["min_luminance"] = float(min_lum)

        # Content Light Level
        elif side_type == "Content light level metadata":
            if "max_content" in side_data:
                hdr_info["max_cll"] = int(side_data["max_content"])
            if "max_average" in side_data:
                hdr_info["max_fall"] = int(side_data["max_average"])

    return hdr_info


def _parse_bit_depth(pix_fmt: str | None) -> int | None:
    """Extract bit depth from pixel format (e.g., yuv420p -> 8, yuv420p10le -> 10)."""
    if not pix_fmt:
        return None

    # Common patterns for bit depth in pixel format names
    if "10le" in pix_fmt or "10be" in pix_fmt or "p010" in pix_fmt:
        return 10
    elif "12le" in pix_fmt or "12be" in pix_fmt or "p012" in pix_fmt:
        return 12
    elif "16le" in pix_fmt or "16be" in pix_fmt or "p016" in pix_fmt:
        return 16
    else:
        # Default to 8-bit for most common formats
        return 8


def file_identity(info: os.stat_result) -> str | None:
    return f"{info.st_dev}:{info.st_ino}" if info.st_ino else None


def _file_modified_at(file_stat: os.stat_result) -> datetime:
    """Return a stable UTC timestamp for filesystem change detection."""
    return datetime.fromtimestamp(file_stat.st_mtime, UTC).replace(tzinfo=None)


def _has_scanned_metadata(media_file: MediaFile) -> bool:
    """Return whether a media row already has ffprobe-derived metadata."""
    return any(
        value is not None
        for value in (
            media_file.duration,
            media_file.width,
            media_file.height,
            media_file.codec,
            media_file.bitrate,
        )
    )


def _has_file_changed(media_file: MediaFile, file_stat: os.stat_result, modified_at: datetime) -> bool:
    """Return whether the media file differs from the last known filesystem state."""
    if media_file.file_size != file_stat.st_size:
        return True

    return media_file.file_modified_at is not None and media_file.file_modified_at != modified_at


def _update_media_file_metadata(
    media_file: MediaFile,
    metadata: dict,
    file_stat: os.stat_result,
    modified_at: datetime,
) -> None:
    """Apply freshly extracted media metadata and filesystem state to a media row."""
    media_file.file_size = file_stat.st_size
    media_file.file_modified_at = modified_at
    media_file.duration = metadata.get("duration")
    media_file.width = metadata.get("width")
    media_file.height = metadata.get("height")
    media_file.codec = metadata.get("codec")
    media_file.bitrate = metadata.get("bitrate")


def extract_video_metadata(file_path: Path) -> dict:  # ruff: ignore[complex-structure]
    """Extract video metadata using ffprobe.

    Returns a dictionary with duration, width, height, codec, bitrate,
    and track information (video_tracks, audio_tracks, subtitle_tracks).
    """
    try:
        result = background_process.run(
            [
                *BACKGROUND_PREFIX,
                "ffprobe",
                "-threads",
                "1",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(file_path),
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        if result.returncode != 0:
            logger.warning(f"ffprobe failed for {file_path}: {result.stderr}")
            raise MetadataExtractionError(f"ffprobe exited with status {result.returncode}")

        data = json.loads(result.stdout)
        # Album art is a video stream in ffprobe. Preserve absolute indices
        # while excluding it from both default selection and the track list.
        streams = [
            stream for stream in data.get("streams", []) if not stream.get("disposition", {}).get("attached_pic")
        ]
        if not any(stream.get("codec_type") == "video" for stream in streams):
            raise MetadataExtractionError("ffprobe found no video stream")

        metadata = {}

        # Extract format information
        format_info = data.get("format", {})
        if "duration" in format_info:
            metadata["duration"] = float(format_info["duration"])
        if "bit_rate" in format_info:
            metadata["bitrate"] = int(format_info["bit_rate"])

        # Extract video tracks
        video_tracks = []
        for stream in streams:
            if stream.get("codec_type") == "video":
                # Parse HDR metadata from side data
                side_data = stream.get("side_data_list", [])
                hdr_info = _parse_hdr_metadata(side_data)
                dv = next((x for x in side_data if "dv_profile" in x), {})

                track = {
                    "stream_index": stream.get("index"),
                    "codec": (stream.get("codec_name") or "").strip() or "unknown",
                    "codec_tag": stream.get("codec_tag_string"),
                    "width": stream.get("width"),
                    "height": stream.get("height"),
                    "bitrate": stream.get("bit_rate"),
                    "fps": _parse_fps(stream.get("r_frame_rate")),
                    "language": stream.get("tags", {}).get("language"),
                    "title": stream.get("tags", {}).get("title"),
                    "is_default": stream.get("disposition", {}).get("default", 0) == 1,
                    # Enhanced metadata for transcoding decisions
                    "profile": stream.get("profile"),
                    "level": stream.get("level"),
                    "pixel_format": stream.get("pix_fmt"),
                    "bit_depth": _parse_bit_depth(stream.get("pix_fmt")),
                    "color_range": stream.get("color_range"),
                    "color_space": stream.get("color_space"),
                    "color_primaries": stream.get("color_primaries"),
                    "color_transfer": stream.get("color_transfer") or "unknown",
                    # HDR metadata
                    "max_luminance": hdr_info.get("max_luminance"),
                    "min_luminance": hdr_info.get("min_luminance"),
                    "dv_profile": dv.get("dv_profile"),
                    "dv_compatibility": dv.get("dv_bl_signal_compatibility_id"),
                    "hdr10_plus": any(
                        "2094-40" in x.get("side_data_type", "") or "HDR10+" in x.get("side_data_type", "")
                        for x in side_data
                    ),
                    "max_cll": hdr_info.get("max_cll"),
                    "max_fall": hdr_info.get("max_fall"),
                }
                video_tracks.append(track)

        # Extract audio tracks
        audio_tracks = []
        for stream in streams:
            if stream.get("codec_type") == "audio":
                track = {
                    "stream_index": stream.get("index"),
                    "codec": (stream.get("codec_name") or "").strip() or "unknown",
                    "language": stream.get("tags", {}).get("language"),
                    "title": stream.get("tags", {}).get("title"),
                    "channels": stream.get("channels"),
                    "profile": stream.get("profile"),
                    "bitrate": stream.get("bit_rate"),
                    "is_default": stream.get("disposition", {}).get("default", 0) == 1,
                    "sample_rate": stream.get("sample_rate"),
                }
                audio_tracks.append(track)

        # Extract subtitle tracks
        subtitle_tracks = []
        for stream in streams:
            if stream.get("codec_type") == "subtitle":
                track = {
                    "stream_index": stream.get("index"),
                    "codec": (stream.get("codec_name") or "").strip() or "unknown",
                    "language": stream.get("tags", {}).get("language"),
                    "title": stream.get("tags", {}).get("title"),
                    "hearing_impaired": stream.get("disposition", {}).get("hearing_impaired", 0) == 1,
                    "commentary": stream.get("disposition", {}).get("comment", 0) == 1,
                    "is_forced": stream.get("disposition", {}).get("forced", 0) == 1,
                    "is_default": stream.get("disposition", {}).get("default", 0) == 1,
                }
                subtitle_tracks.append(track)

        # Keep legacy fields consistent with playback track selection.
        if video_tracks:
            first_video = next((track for track in video_tracks if track["is_default"]), video_tracks[0])
            if width := first_video.get("width"):
                metadata["width"] = int(width)
            if height := first_video.get("height"):
                metadata["height"] = int(height)
            if first_video.get("codec"):
                metadata["codec"] = first_video["codec"]

        metadata["video_tracks"] = video_tracks
        metadata["audio_tracks"] = audio_tracks
        metadata["subtitle_tracks"] = subtitle_tracks

        return metadata

    except MetadataExtractionError:
        raise
    except subprocess.TimeoutExpired as exc:
        raise MetadataExtractionError("ffprobe timed out after 30 seconds") from exc
    except json.JSONDecodeError as exc:
        raise MetadataExtractionError("ffprobe returned invalid JSON") from exc
    except Exception as exc:
        logger.exception("Error extracting metadata for %s", file_path)
        raise MetadataExtractionError(f"ffprobe metadata extraction failed ({type(exc).__name__})") from exc


def _add_tracks(session: AsyncSession, media_file: MediaFile, metadata: dict) -> None:
    """Create or update track records for a media file.

    Args:
        session: Database session
        media_file: MediaFile instance
        metadata: Metadata dictionary with video_tracks, audio_tracks, subtitle_tracks
    """
    # Create video tracks
    for track_data in metadata.get("video_tracks", []):
        video_track = VideoTrack(
            media_file_id=media_file.id,
            stream_index=track_data.get("stream_index", 0),
            codec=track_data.get("codec") or "unknown",
            codec_tag=track_data.get("codec_tag"),
            width=track_data.get("width"),
            height=track_data.get("height"),
            bitrate=track_data.get("bitrate"),
            fps=track_data.get("fps"),
            language=track_data.get("language"),
            title=track_data.get("title"),
            is_default=track_data.get("is_default", False),
            # Enhanced metadata
            profile=track_data.get("profile"),
            level=track_data.get("level"),
            pixel_format=track_data.get("pixel_format"),
            bit_depth=track_data.get("bit_depth"),
            color_range=track_data.get("color_range"),
            color_space=track_data.get("color_space"),
            color_primaries=track_data.get("color_primaries"),
            color_transfer=track_data.get("color_transfer"),
            max_luminance=track_data.get("max_luminance"),
            min_luminance=track_data.get("min_luminance"),
            dv_profile=track_data.get("dv_profile"),
            dv_compatibility=track_data.get("dv_compatibility"),
            hdr10_plus=track_data.get("hdr10_plus", False),
            max_cll=track_data.get("max_cll"),
            max_fall=track_data.get("max_fall"),
        )
        session.add(video_track)

    # Create audio tracks
    for track_data in metadata.get("audio_tracks", []):
        audio_track = AudioTrack(
            media_file_id=media_file.id,
            stream_index=track_data.get("stream_index", 0),
            codec=track_data.get("codec") or "unknown",
            language=track_data.get("language"),
            title=track_data.get("title"),
            channels=track_data.get("channels"),
            profile=track_data.get("profile") or "",
            bitrate=track_data.get("bitrate"),
            is_default=track_data.get("is_default", False),
            sample_rate=track_data.get("sample_rate"),
        )
        session.add(audio_track)

    # Create subtitle tracks
    for track_data in metadata.get("subtitle_tracks", []):
        subtitle_track = SubtitleTrack(
            media_file_id=media_file.id,
            stream_index=track_data.get("stream_index", 0),
            codec=track_data.get("codec") or "unknown",
            language=track_data.get("language"),
            title=track_data.get("title"),
            hearing_impaired=track_data.get("hearing_impaired", False),
            commentary=track_data.get("commentary", False),
            is_forced=track_data.get("is_forced", False),
            is_default=track_data.get("is_default", False),
        )
        session.add(subtitle_track)


def _stat_batch(entries: list[tuple[Path, str, str]]) -> dict[Path, os.stat_result]:
    result = {}
    for path, _, _ in entries:
        try:
            result[path] = path.stat()
        except OSError:
            logger.warning("Cannot stat %s, preserving existing record", path, exc_info=True)
    return result


async def _probe(path: Path, file_id: int | None = None) -> tuple[Path, dict | MetadataExtractionError]:
    try:
        with activity.track("probe", file_id=file_id):
            return path, await video_budget.run(extract_video_metadata, path)
    except MetadataExtractionError as error:
        return path, error


async def _write_rows(session: AsyncSession, rows: list[tuple[MediaFile, dict | None, bool]]) -> None:
    session.add_all([row for row, _, _ in rows])
    await session.flush()
    changed = [row.id for row, metadata, new in rows if metadata is not None and not new]
    if changed:
        for track in (VideoTrack, AudioTrack, SubtitleTrack):
            await session.execute(delete(track).where(track.media_file_id.in_(changed)))
    for row, metadata, _ in rows:
        if metadata is not None:
            _add_tracks(session, row, metadata)
    await session.flush()


type ProbeInput = tuple[Path, os.stat_result, MediaFile | None, dict | MetadataExtractionError]


async def _persist_probes(
    session: AsyncSession,
    batch: list[ProbeInput],
    stats: dict[str, int | bool],
    trailers: dict[Path, str],
) -> None:
    if not batch:
        return
    # Mutate ORM objects only inside the savepoint. A rejected track must not
    # destroy a prior snapshot or expire unrelated rows in the scan session.
    delta: dict[str, int | bool] = dict.fromkeys(("new", "updated", "restored", "failed"), 0)
    try:
        async with session.begin_nested():
            rows = []
            for path, info, existing, result in batch:
                entry = _apply_probe(path, info, existing, result, delta)
                entry[0].trailer_for = trailers.get(path)
                rows.append(entry)
            await _write_rows(session, rows)
    except (IntegrityError, DataError, OverflowError) as exc:
        # Retry only failed groups. Operational errors (disk full, locks, etc.)
        # must still fail the job rather than being attributed to a media file.
        for _, _, existing, _ in batch:
            if existing is not None:
                await session.refresh(existing)
        if len(batch) > 1:
            middle = len(batch) // 2
            await _persist_probes(session, batch[:middle], stats, trailers)
            await _persist_probes(session, batch[middle:], stats, trailers)
            batch.clear()
            return
        path, info, existing, result = batch[0]
        if isinstance(result, MetadataExtractionError):
            raise
        reason = str(getattr(exc, "orig", exc))[:500]
        logger.warning("Cannot store metadata for %s: %s", path, reason)
        delta = dict.fromkeys(delta, 0)
        failed = _apply_probe(path, info, existing, MetadataExtractionError(reason), delta)
        failed[0].trailer_for = trailers.get(path)
        await _write_rows(session, [failed])
    await session.commit()
    for key, count in delta.items():
        stats[key] += count
    activity.catalogue_changed()
    batch.clear()


class _PlaybackStarted(Exception):
    """Discard a partial walk so it cannot be used to mark missing files."""


async def _scan_checkpoint(job_id: str | None) -> None:
    await video_budget.wait_for_idle(lambda: bool(job_id and is_cancellation_requested(job_id)))


def _collect_roots(library: Library, job_id: str | None):
    roots: list[str] = []
    entries: list[tuple[Path, str, str]] = []
    trailers: dict[Path, str] = {}
    for folder in library.paths:
        path = Path(folder)
        try:
            if not path.is_dir():
                logger.warning("Unavailable library folder: %s", path)
                continue
            files = _collect_video_files(path, job_id)
        except OSError:
            if len(library.paths) == 1:
                raise
            logger.exception("Skipping unreadable library folder: %s", path)
            continue
        if files is None:
            return None
        roots.append(folder)
        entries.extend(files)
        trailers.update(trailer_targets([p for p, _, _ in files], path, library.library_type in {"show", "tv_show"}))
    return roots, entries, trailers


async def index_entries(
    session: AsyncSession,
    entries: list[tuple[Path, str, str]],
    stats: dict[str, int | bool],
    job_id: str | None,
    trailers: dict[Path, str],
) -> None:
    # Keep small incremental scans synchronous. A large import publishes local
    # identities first, without waiting for any external process or provider.
    bulk = len(entries) >= 100
    marker = object()
    if bulk:
        indexing.add(marker)
    try:
        for batch in batched(entries, 100 if bulk else 500):
            await _scan_checkpoint(job_id)
            if job_id and is_cancellation_requested(job_id):
                break
            await _scan_batch(session, list(batch), stats, job_id, trailers, bulk=bulk)
    finally:
        indexing.discard(marker)


async def scan_library_path(
    session: AsyncSession, library_path: Library, job_id: str | None = None
) -> dict[str, int | bool]:
    """Only the coordinator touches the ORM. Never hold a write lock over disk I/O or probes."""
    stats: dict[str, int | bool] = {
        "new": 0,
        "updated": 0,
        "deleted": 0,
        "restored": 0,
        "cancelled": False,
        "failed": 0,
    }
    while True:
        await _scan_checkpoint(job_id)
        if job_id and is_cancellation_requested(job_id):
            collected = None
            break
        try:
            collected = await asyncio.to_thread(_collect_roots, library_path, job_id)
            break
        except _PlaybackStarted:
            continue
    unmatched = await unmatched_before_scan(session, library_path)
    if collected is None:
        if job_id:
            mark_job_cancelled(job_id)
        stats["cancelled"] = True
        return stats
    roots, entries, trailers = collected
    if not roots:
        return stats
    if job_id:
        update_job_progress(job_id, files_total=len(entries), files_processed=0)
    seen = {str(p) for p, _, _ in entries}
    await index_entries(session, entries, stats, job_id, trailers)
    stats.pop("processed", None)
    await _scan_checkpoint(job_id)
    if job_id and is_cancellation_requested(job_id):
        stats.pop("io_error", None)
        mark_job_cancelled(job_id)
        stats["cancelled"] = True
        return stats
    # Incomplete directory/stat reads must not turn into mass deletions.
    if not stats.pop("io_error", False):
        records = await session.execute(
            select(MediaFile.id, MediaFile.file_path).where(library_file_filter(roots), MediaFile.deleted_at.is_(None))
        )
        missing = [row.id for row in records if row.file_path not in seen]
        for ids in batched(missing, 500):
            await session.execute(update(MediaFile).where(MediaFile.id.in_(ids)).values(deleted_at=datetime.now(UTC)))
        stats["deleted"] = len(missing)
        library_path.last_scan_at = datetime.now(UTC).replace(tzinfo=None)
        session.add(library_path)
        queued = await enqueue_scan_retries(session, library_path, unmatched)
        recovered = await recover_absolute_numbers(session, library_path)
        await session.commit()
        if missing or queued or recovered:
            activity.catalogue_changed()
        reclassified = await recover_orphan_movies(session, library_path, roots)
        if reclassified:
            logger.info("Reclassified %d orphan movie files in TV library %s", reclassified, library_path.id)
    if job_id:
        update_job_progress(job_id, files_processed=len(entries), current_file=None)
    return stats


def _apply_probe(
    path: Path,
    info: os.stat_result,
    row: MediaFile | None,
    result: dict | MetadataExtractionError,
    stats: dict[str, int | bool],
) -> tuple[MediaFile, dict | None, bool]:
    new = row is None
    if row is None:
        row = MediaFile(
            file_path=str(path),
            file_name=path.name,
            file_extension=path.suffix.lower(),
            file_size=info.st_size,
        )
    elif row.deleted_at is not None:
        stats["restored"] += 1
    restored = row.deleted_at is not None
    row.deleted_at = None
    attempted_at = datetime.now(UTC).replace(tzinfo=None)
    row.last_scan_attempt_at = attempted_at
    row.pending_probe = None
    if isinstance(result, MetadataExtractionError):
        stats["failed"] += 1
        row.scan_error = str(result)[:500]
        return row, None, new
    else:
        if new or not restored:
            stats["new" if new else "updated"] += 1
        if not new and _has_file_changed(row, info, _file_modified_at(info)):
            row.thumbnail_path = None
            row.thumbnail_retry_at = None
        row.file_identity = file_identity(info)
        _update_media_file_metadata(row, result, info, _file_modified_at(info))
        row.scan_error = None
        row.scanned_at = attempted_at
        return row, result, new


async def _persist_file_changes(session: AsyncSession, rows: list[tuple[MediaFile, dict | None, bool]]) -> None:
    if rows:
        await _write_rows(session, rows)
        await session.commit()
        activity.catalogue_changed()


def _index_probe(
    row: MediaFile | None,
    path: Path,
    info: os.stat_result,
    modified: datetime,
    new_files: list[MediaFile],
    stats: dict[str, int | bool],
    trailers: dict[Path, str],
) -> None:
    if row is None:
        row = MediaFile(
            file_path=str(path),
            file_name=path.name,
            file_extension=path.suffix.lower(),
            file_identity=file_identity(info),
            file_size=info.st_size,
            file_modified_at=modified,
        )
        new_files.append(row)
        stats["new"] += 1
    elif row.deleted_at is not None:
        row.deleted_at = None
        stats["restored"] += 1
    else:
        stats["updated"] += 1
    row.trailer_for = trailers.get(path)
    row.pending_probe = uuid.uuid4().hex


async def _scan_batch(
    session: AsyncSession,
    entries: list[tuple[Path, str, str]],
    stats: dict[str, int | bool],
    job_id: str | None,
    trailers: dict[Path, str],
    *,
    bulk: bool = False,
) -> None:
    files = await asyncio.to_thread(_stat_batch, entries)
    if len(files) != len(entries):
        stats["failed"] += len(entries) - len(files)
        stats["io_error"] = True
    existing = {
        row.file_path: row
        for row in await session.scalars(select(MediaFile).where(MediaFile.file_path.in_([str(p) for p in files])))
    }
    # Only re-probe legacy streams that can contain Dolby Vision or HDR10+.
    legacy_tracks = (
        set(
            await session.scalars(
                select(VideoTrack.media_file_id).where(
                    VideoTrack.media_file_id.in_([file.id for file in existing.values()]),
                    VideoTrack.codec.in_(["hevc", "h265", "av1"]),
                    VideoTrack.hdr10_plus.is_(None),
                )
            )
        )
        if any(f.codec in {"hevc", "h265", "av1"} for f in existing.values())
        else set()
    )
    if existing:
        legacy_tracks.update(
            await session.scalars(
                select(AudioTrack.media_file_id).where(
                    AudioTrack.media_file_id.in_([file.id for file in existing.values()]),
                    AudioTrack.codec.in_(["eac3", "truehd", "dts"]),
                    AudioTrack.profile.is_(None),
                )
            )
        )
    await session.commit()
    rows: list[tuple[MediaFile, dict | None, bool]] = []
    new_files: list[MediaFile] = []
    probes = []
    for path, info in files.items():
        row = existing.get(str(path))
        modified = _file_modified_at(info)
        if (
            row is None
            or row.id in legacy_tracks
            or row.scan_error
            or _has_file_changed(row, info, modified)
            or not _has_scanned_metadata(row)
        ):
            if not bulk:
                probes.append(path)
                continue
            _index_probe(row, path, info, modified, new_files, stats, trailers)
            stats["processed"] = stats.get("processed", 0) + 1
            continue
        if (
            row.deleted_at is not None
            or row.file_modified_at is None
            or row.trailer_for != trailers.get(path)
            or row.file_identity != file_identity(info)
        ):
            row.file_identity = file_identity(info)
            row.trailer_for = trailers.get(path)
            if row.deleted_at is not None:
                stats["restored"] += 1
                row.deleted_at = None
            row.file_modified_at = modified
            rows.append((row, None, False))
        stats["processed"] = stats.get("processed", 0) + 1
    if job_id:
        update_job_progress(job_id, files_processed=int(stats.get("processed", 0)))
    if bulk and new_files:
        await index_new_files(session, new_files)
    elif bulk and session.dirty:
        await session.commit()
        activity.catalogue_changed()
    else:
        await _persist_file_changes(session, rows)
    if probes:
        await _probe_batch(session, probes, existing, files, stats, job_id, trailers)


async def _probe_batch(
    session: AsyncSession,
    probes: list[Path],
    existing: dict[str, MediaFile],
    files: dict[Path, os.stat_result],
    stats: dict[str, int | bool],
    job_id: str | None,
    trailers: dict[Path, str],
) -> None:
    batch: list[ProbeInput] = []
    remaining = iter(probes)
    pending = set()
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 1
    async with asyncio.TaskGroup() as group:
        while True:
            await _scan_checkpoint(job_id)
            while len(pending) < video_budget.limit and not (job_id and is_cancellation_requested(job_id)):
                path = next(remaining, None)
                if path is None:
                    break
                pending.add(group.create_task(_probe(path, existing[str(path)].id if str(path) in existing else None)))
            if not pending:
                break
            done, pending = await asyncio.wait(
                pending, timeout=max(0, deadline - loop.time()) if batch else None, return_when=asyncio.FIRST_COMPLETED
            )
            for task in done:
                path, result = task.result()
                batch.append((path, files[path], existing.get(str(path)), result))
                stats["processed"] = stats.get("processed", 0) + 1
                if job_id:
                    update_job_progress(job_id, files_processed=int(stats["processed"]), current_file=str(path))
                if len(batch) >= 25:
                    await _persist_probes(session, batch, stats, trailers)
                    deadline = loop.time() + 1
            if loop.time() >= deadline:
                await _persist_probes(session, batch, stats, trailers)
                deadline = loop.time() + 1
    await _persist_probes(session, batch, stats, trailers)


def _raise_walk_error(error: OSError) -> None:
    raise error


def _collect_video_files(path: Path, job_id: str | None) -> list[tuple[Path, str, str]] | None:
    files_to_scan = []
    for root, _directories, files in os.walk(path, onerror=_raise_walk_error):
        if video_budget.playing:
            raise _PlaybackStarted
        if job_id and is_cancellation_requested(job_id):
            return None
        for name in files:
            file_path = Path(root) / name
            extension = file_path.suffix.lower()
            if extension in VIDEO_EXTENSIONS:
                files_to_scan.append((file_path, name, extension))
    return files_to_scan


async def scan_all_libraries(
    scheduler: AsyncIOScheduler | None = None,
) -> dict[str, int]:
    """Scan all enabled library paths by spawning individual per-library scan jobs.

    Args:
        scheduler: Optional scheduler instance to spawn per-library jobs

    Returns:
        Statistics about scheduled jobs (count of libraries to scan).
    """
    async with async_session_maker() as session:
        # Get all enabled library paths
        library_paths = await session.scalars(select(Library).where(Library.enabled))
        libraries_list = list(library_paths)

        if not libraries_list:
            logger.info("No library paths configured for scanning")
            return {"libraries_scheduled": 0}

        # If scheduler is provided, spawn per-library scan jobs
        if scheduler:
            logger.info(f"Scheduling scans for {len(libraries_list)} libraries")
            for library in libraries_list:
                schedule_library_scan(scheduler, library.id, library.name)
            logger.info(f"Scheduled {len(libraries_list)} library scan jobs")
            return {"libraries_scheduled": len(libraries_list)}
        else:
            # Fallback: scan directly (for backwards compatibility or if no scheduler)
            logger.warning("No scheduler provided to scan_all_libraries, scanning directly (not recommended)")
            total_stats = {"new": 0, "updated": 0, "deleted": 0, "restored": 0}
            for library_path in libraries_list:
                stats = await scan_library_path(session, library_path)
                for key in total_stats:
                    total_stats[key] += stats.get(key, 0)

            logger.info(
                f"Total scan results: {total_stats['new']} new, {total_stats['updated']} updated, "
                f"{total_stats['deleted']} deleted, {total_stats['restored']} restored"
            )
            return total_stats


@asynccontextmanager
async def scan_root(root: Path | set[Path], job_id: str | None = None):
    """Serialize overlapping paths, including incremental scans."""
    roots = {root} if isinstance(root, Path) else root
    acquired = False
    async with _roots_changed:
        while any(
            path.is_relative_to(active) or active.is_relative_to(path) for active in _active_roots for path in roots
        ):
            if job_id and is_cancellation_requested(job_id):
                break
            try:
                await asyncio.wait_for(_roots_changed.wait(), 1)
            except TimeoutError:
                continue
        else:
            _active_roots.update(roots)
            acquired = True
    try:
        yield acquired
    finally:
        if acquired:
            async with _roots_changed:
                _active_roots.difference_update(roots)
                _roots_changed.notify_all()


async def scan_library_job(
    library_id: int, library_name: str | None = None, job_id: str | None = None
) -> dict[str, int | bool]:
    """Wrapper for scanning a single library (used by one-off jobs).

    Args:
        library_id: Library ID to scan
        library_name: Library name - used for display purposes only
        job_id: Job ID for progress tracking and cancellation

    Returns:
        Scan statistics dictionary

    Raises:
        ValueError: If library not found
    """
    if library_id in _RUNNING_LIBRARY_SCANS:
        logger.info("Library %s is already being scanned; skipping duplicate request", library_id)
        return {"skipped": True}

    _RUNNING_LIBRARY_SCANS[library_id] = job_id
    try:
        await _scan_checkpoint(job_id)
        async with async_session_maker() as session:
            library = await session.get(Library, library_id)
            if not library:
                raise ValueError(f"Library {library_id} not found")

            while True:
                folders = library.paths
                roots = await asyncio.to_thread(lambda folders=folders: {Path(folder).resolve() for folder in folders})
                await session.commit()
                async with scan_root(roots, job_id) as acquired:
                    if not acquired:
                        if job_id:
                            mark_job_cancelled(job_id)
                        return {"cancelled": True}
                    await session.refresh(library)
                    if library.paths != folders:
                        continue
                    await session.commit()
                    logger.info("Starting scan job for library %s: %s", library_id, folders)
                    stats = await scan_library_path(session, library, job_id)
                    if stats.get("cancelled"):
                        return stats
                    # A path edit during a running scan reuses this job. Pick up
                    # newly configured folders before releasing that job ID.
                    await session.refresh(library)
                    if library.paths == folders:
                        logger.info("Library scan job completed: %s", stats)
                        return stats
    finally:
        _RUNNING_LIBRARY_SCANS.pop(library_id, None)


def schedule_library_scan(scheduler: AsyncIOScheduler, library_id: int, library_name: str | None = None) -> str:
    """Create a one-off job to scan a specific library.

    Args:
        scheduler: APScheduler instance
        library_id: Library ID to scan
        library_name: Library name for display purposes

    Returns:
        Job ID for tracking
    """
    running_id = _RUNNING_LIBRARY_SCANS.get(library_id)
    if running_id:
        return running_id
    for pending_job in scheduler.get_jobs():
        if pending_job.func == scan_library_job and pending_job.kwargs.get("library_id") == library_id:
            return pending_job.id

    job_id = f"scan_library_{library_id}_{uuid.uuid4().hex}"

    scheduler.add_job(
        func=scan_library_job,
        trigger="date",
        run_date=datetime.now(UTC),
        id=job_id,
        kwargs={
            "library_id": library_id,
            "library_name": library_name,
            "job_id": job_id,
        },
        name=f"Library {library_id} Scan",
    )

    # Ensure state is initialized with library name immediately after job creation
    # This prevents the state from being created with just the ID
    from app.services.jobs import _ensure_state

    state = _ensure_state(job_id, scheduler)
    if library_name and state.fallback_name == f"Library Scanner: {library_id}":
        # Update state with library name if it was created with just the ID
        state.fallback_name = f"Library Scanner: {library_name}"

    logger.info(f"Scheduled one-off scan job {job_id} for library {library_id}")
    return job_id


async def cleanup_deleted_media(grace_period_days: int = 30) -> int:
    """Permanently delete media files marked as deleted beyond grace period.

    Args:
        grace_period_days: Number of days to keep deleted files before permanent deletion

    Returns:
        Number of files permanently deleted
    """
    async with async_session_maker() as session:
        cutoff_date = datetime.now(UTC) - timedelta(days=grace_period_days)

        # Find all files marked as deleted before the cutoff date
        result = await session.execute(
            select(MediaFile).where(MediaFile.deleted_at.isnot(None), MediaFile.deleted_at < cutoff_date)
        )
        files_to_delete = result.scalars().all()

        if not files_to_delete:
            logger.info("No deleted media files to clean up")
            return 0

        count = len(files_to_delete)
        logger.info(f"Cleaning up {count} deleted media files older than {grace_period_days} days")

        # Delete the files
        for file in files_to_delete:
            await session.delete(file)

        await session.commit()
        logger.info(f"Permanently deleted {count} media files")
        return count
