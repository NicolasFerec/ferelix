import asyncio
import contextlib
import logging
import math
import os
import re
import shlex
from collections import deque
from datetime import UTC, datetime, timedelta
from functools import cached_property
from pathlib import Path
from time import monotonic
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, or_, select, update

from app.database import async_session_maker
from app.models import MediaFile, PlaybackSession, TranscodingJob
from app.models.settings import GpuPolicy
from app.models.transcoding import TranscodingJobStatus
from app.services.stream_builder import select_video_track
from app.services.streaming_io import is_playlist_ready
from app.services.transcoding.codecs import IMAGE_SUBTITLE_CODECS, TEXT_SUBTITLE_CODECS
from app.services.transcoding.commands import HlsCommandBuilder, HlsCommandOptions
from app.services.transcoding.files import read_process_messages, remove_output_path, terminate_process
from app.services.transcoding.handoff import Splice
from app.services.transcoding.hardware import HardwareAcceleration, HardwareAccelerationStatus
from app.services.transcoding.pressure import resource_pressure
from app.services.transcoding.probe_cache import load_or_probe
from app.services.transcoding.scheduling import Choice, Lease, Scheduler
from app.services.transcoding.subtitles import extract_subtitle_to_webvtt
from app.services.transcoding.throttling import PlaybackBuffer, pause_encoder, resume_before_stop

logger = logging.getLogger(__name__)

STALE_RUNNING_JOB_AFTER = timedelta(minutes=10)
HLS_PLAYLIST_STARTUP_TIMEOUT = 120.0
HLS_REMUX_PLAYLIST_STARTUP_TIMEOUT = 60.0


def _float_from_env(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError:
        return default
    return max(value, 1.0) if math.isfinite(value) else default


class FFmpegTranscoder:
    def __init__(self, temp_dir: str | None = None, ffmpeg_path: str | None = None):
        self.ffmpeg_path = ffmpeg_path or os.getenv("FERELIX_FFMPEG_PATH", "ffmpeg")
        self.temp_dir = Path(temp_dir or os.getenv("FERELIX_TRANSCODE_DIR", "/tmp/ferelix-transcode"))
        self.temp_dir.mkdir(parents=True, exist_ok=True, mode=0o755)
        self.temp_dir.chmod(0o755)

        self._active_jobs: dict[str, asyncio.subprocess.Process] = {}
        self._background_tasks: set[asyncio.Task[None]] = set()
        self._playback_buffers: dict[str, PlaybackBuffer] = {}

        self.hw_accel = HardwareAcceleration(self.ffmpeg_path)
        self._probe: asyncio.Task[None] | None = None
        self._refreshing = False
        self.scheduler = Scheduler(self.hw_accel)
        self.commands = HlsCommandBuilder(self.ffmpeg_path, self.hw_accel)

        self.progress_patterns = {
            "frame": re.compile(r"frame=\s*(\d+)"),
            "fps": re.compile(r"fps=\s*([\d.]+)"),
            "time": re.compile(r"time=(\d{2}):(\d{2}):([\d.]+)"),
            "bitrate": re.compile(r"bitrate=\s*([\d.]+)kbits/s"),
        }

    def set_hardware_device(self, device_id: str | None) -> None:
        """Select the hardware device to use for future transcoding jobs."""
        self.hw_accel.set_selected_device(device_id)

    def set_policy(self, data: dict[str, Any]) -> None:
        self.scheduler.policy = GpuPolicy.model_validate(data)

    def start_detection(self, *, refresh: bool = False) -> asyncio.Task[None]:
        """Share one in-flight probe across requests, including concurrent refreshes."""
        if self._probe is None or self._probe.done():
            self._refreshing = refresh
            self._probe = asyncio.create_task(self._detect(refresh))
        return self._probe

    async def _detect(self, refresh: bool) -> None:
        try:
            results = await asyncio.to_thread(load_or_probe, self.ffmpeg_path, refresh)
            if not results.warnings or not self.hw_accel.devices:
                results.apply(self.scheduler)
            else:
                self.hw_accel.warnings = results.warnings
        except Exception:
            logger.exception("GPU detection failed")
            self.hw_accel.warnings = ["GPU detection failed"]
            self.hw_accel._detected = True

    async def wait_for_hardware(self) -> None:
        if not self.hw_accel._detected:
            await asyncio.shield(self.start_detection())

    async def hardware_status(self, *, refresh: bool = False) -> HardwareAccelerationStatus:
        if refresh:
            if self._probe and not self._probe.done() and not self._refreshing:
                await asyncio.shield(self._probe)
            await asyncio.shield(self.start_detection(refresh=True))
        else:
            await self.wait_for_hardware()
        return self.hw_accel.status()

    async def start_hls_transcode(
        self,
        job_id: str,
        media_file: MediaFile,
        video_codec: str = "h264",
        audio_codec: str = "aac",
        video_bitrate: int | None = None,
        audio_bitrate: int | None = None,
        max_width: int | None = None,
        max_height: int | None = None,
        max_frame_rate: float | None = None,
        segment_duration: int | None = None,
        session_id: str | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
        video_stream_index: int | None = None,
        audio_stream_index: int | None = None,
        subtitle_stream_index: int | None = None,
        start_time: float | None = None,
    ) -> str:
        hls_segment_type = (
            self._copy_hls_segment_type(media_file, video_stream_index) if video_codec == "copy" else "mpegts"
        )
        job_dir, playlist_path, segment_pattern = await self._prepare_job_paths(job_id, hls_segment_type)
        burn_subtitle, is_image_subtitle = self._subtitle_burn_options(media_file, subtitle_stream_index)
        selected_video = select_video_track(media_file, video_stream_index)
        options = HlsCommandOptions(
            duration=media_file.duration,
            width=selected_video.width if selected_video else media_file.width,
            height=selected_video.height if selected_video else media_file.height,
            profile=selected_video.profile if selected_video else None,
            depth=selected_video.bit_depth if selected_video else None,
            input_path=media_file.file_path,
            playlist_path=str(playlist_path),
            segment_pattern=segment_pattern,
            source_video_codec=self._source_video_codec(media_file, video_stream_index),
            source_pixel_format=selected_video.pixel_format if selected_video else None,
            source_color_transfer=selected_video.color_transfer if selected_video else None,
            video_codec=video_codec,
            audio_codec=audio_codec,
            video_bitrate=video_bitrate,
            audio_bitrate=audio_bitrate,
            max_width=max_width,
            max_height=max_height,
            max_frame_rate=max_frame_rate,
            # EVENT players reload on the target duration. Keep it short and stable
            # for video encodes. Copied video is bound to the source keyframes.
            segment_duration=segment_duration if segment_duration is not None else (6 if video_codec == "copy" else 2),
            video_stream_index=video_stream_index,
            audio_stream_index=audio_stream_index,
            subtitle_stream_index=subtitle_stream_index if burn_subtitle else None,
            subtitle_filter_index=next(
                (
                    index
                    for index, track in enumerate(
                        sorted(media_file.subtitle_tracks, key=lambda track: track.stream_index)
                    )
                    if track.stream_index == subtitle_stream_index
                ),
                0,
            ),
            is_image_subtitle=is_image_subtitle,
            start_time=start_time,
            hls_segment_type=hls_segment_type,
            real_frame_rate=self._source_video_frame_rate(media_file, video_stream_index),
        )
        lease = None
        try:
            if video_codec != "copy":
                await self.scheduler.sample()
                if session_id:
                    await self._make_room(options)
                lease = self.scheduler.reserve(job_id, options)
            cmd = self.scheduler.command(lease.choice, options) if lease else self.commands.build_transcode(options)
            await self._mark_job_running(
                job_id,
                cmd,
                job_dir,
                playlist_path,
                session_id,
                client_ip,
                user_agent,
                start_time=start_time,
                video_stream_index=video_stream_index,
                video_codec=video_codec,
                audio_codec=audio_codec,
                video_bitrate=video_bitrate,
                audio_bitrate=audio_bitrate,
                max_width=max_width,
                max_height=max_height,
            )
            return await self._launch_ffmpeg(
                job_id,
                media_file.duration,
                cmd,
                playlist_path,
                _float_from_env("FERELIX_HLS_PLAYLIST_STARTUP_TIMEOUT", HLS_PLAYLIST_STARTUP_TIMEOUT),
                "transcoding",
            )

        except BaseException:
            if lease:
                self._release(job_id)
            raise

    async def start_remux_hls(
        self,
        job_id: str,
        media_file: MediaFile,
        segment_duration: int = 6,
        session_id: str | None = None,
        client_ip: str | None = None,
        user_agent: str | None = None,
        video_stream_index: int | None = None,
        audio_stream_index: int | None = None,
        start_time: float | None = None,
    ) -> str:
        hls_segment_type = self._copy_hls_segment_type(media_file, video_stream_index)
        job_dir, playlist_path, segment_pattern = await self._prepare_job_paths(job_id, hls_segment_type)
        cmd = self.commands.build_remux(
            input_path=media_file.file_path,
            playlist_path=str(playlist_path),
            segment_pattern=segment_pattern,
            segment_duration=segment_duration,
            video_stream_index=video_stream_index,
            source_video_codec=self._source_video_codec(media_file, video_stream_index),
            audio_stream_index=audio_stream_index,
            start_time=start_time,
            hls_segment_type=hls_segment_type,
        )

        await self._mark_job_running(
            job_id,
            cmd,
            job_dir,
            playlist_path,
            session_id,
            client_ip,
            user_agent,
            start_time=start_time,
            video_stream_index=video_stream_index,
            video_codec="copy",
            audio_codec="copy",
        )
        return await self._launch_ffmpeg(
            job_id,
            media_file.duration,
            cmd,
            playlist_path,
            _float_from_env("FERELIX_HLS_REMUX_PLAYLIST_STARTUP_TIMEOUT", HLS_REMUX_PLAYLIST_STARTUP_TIMEOUT),
            "remuxing",
        )

    async def stop_job(self, job_id: str) -> bool:
        """Gracefully stop a running transcoding job."""
        process = self._active_jobs.get(job_id)
        if not process:
            found, output_path = await self._cancel_persisted_job(job_id, terminate_by_pid=True)
            if not found:
                return False
            await asyncio.to_thread(remove_output_path, output_path)
            return True

        stopped = False
        try:
            await self._stop_owned(job_id, process)
            stopped = True
            # Only report cancellation once the process has actually exited.
            # Conditional monitor updates cannot overwrite this terminal state.
            output_path = await self._set_terminal_status(job_id, TranscodingJobStatus.CANCELLED)
            await asyncio.to_thread(remove_output_path, output_path)
            return True
        except Exception as exc:
            logger.exception("Failed to stop FFmpeg job %s", job_id)
            await self._mark_job_failed(job_id, f"Failed to stop job: {exc}")
            return False
        finally:
            if stopped or process.returncode is not None:
                self._active_jobs.pop(job_id, None)
                self._release(job_id)
                getattr(self, "_playback_buffers", {}).pop(job_id, None)

    def _release(self, job_id: str) -> None:
        if hasattr(self, "scheduler") and (lease := self.scheduler.jobs.pop(job_id, None)):
            self.scheduler.released(lease.choice)

    def _track(self, task: asyncio.Task[None]) -> None:
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)

    async def _stop_owned(self, job: str, process: asyncio.subprocess.Process) -> None:
        lease = self.scheduler.jobs.get(job) if hasattr(self, "scheduler") else None
        if lease:
            lease.stopping = True
            async with lease.lock:
                process = self._active_jobs.get(job, process)
                await self._stop_process(process)
        else:
            await self._stop_process(process)

    async def _make_room(self, options: HlsCommandOptions) -> None:
        """Prefer a buffered handoff before a scarce stream occupies the last alternate slot."""
        scheduler = self.scheduler
        if os.name not in {"posix", "nt"} or self.hw_accel.selected_device != "auto":
            return
        level = scheduler.pick(options).level
        if level >= 4:
            return
        for job, lease in list(scheduler.jobs.items()):
            old = self._active_jobs.get(job)
            buffer = self._playback_buffers.get(job)
            if not old or old.returncode is not None or not buffer or not buffer.ready or buffer.ahead_seconds < 30:
                continue
            if lease.lock.locked() or lease.stopping or monotonic() < lease.cooldown:
                continue
            if scheduler.pick(options, only=lease.choice.key, ignore=job).level <= level:
                continue
            dest = scheduler.pick(lease.options, exclude=lease.choice.key)
            if not dest.device or dest.level < lease.choice.level or dest.load > 0.75:
                continue
            dest.reason = "scarcity"
            async with lease.lock:
                await self._replace(job, lease, dest, old, lease.options.duration)
            return

    async def _balance(self, job: str, duration: float | None) -> None:
        scheduler = self.scheduler
        while job in scheduler.jobs:
            await asyncio.sleep(4)
            try:
                await scheduler.sample()
                buffer = self._playback_buffers.get(job)
                lease = scheduler.jobs.get(job)
                process = self._active_jobs.get(job)
                if (
                    not buffer
                    or not buffer.session_id
                    or not lease
                    or not process
                    or process.returncode is not None
                    or lease.stopping
                    or not buffer.ready
                    or os.name not in {"posix", "nt"}
                ):
                    continue
                short = buffer.ahead_seconds < max(20, 3 * lease.options.segment_duration)
                choice = scheduler.plan(job, rescue_only=short)
                if not choice:
                    continue
                if choice.reason == "consolidate" and (
                    not duration or duration - buffer.position < 300 or buffer.ahead_seconds < 45
                ):
                    continue
                async with lease.lock:
                    if not lease.stopping and self._active_jobs.get(job) is process:
                        await self._replace(job, lease, choice, process, duration)
            except Exception:
                logger.exception("Could not rebalance %s", job)

    async def _claim_replacement(
        self,
        job: str,
        lease: Lease,
        buffer: PlaybackBuffer,
        old: asyncio.subprocess.Process,
        replacement: asyncio.subprocess.Process,
        cmd: list[str],
        splice: Splice | None,
        retry: bool,
    ) -> None:
        async with async_session_maker() as session:
            owned = (
                select(PlaybackSession.id)
                .where(
                    PlaybackSession.id == buffer.session_id,
                    PlaybackSession.status == "active",
                    PlaybackSession.playback_generation == buffer.generation,
                )
                .exists()
            )
            claimed = await session.scalar(
                update(TranscodingJob)
                .where(
                    TranscodingJob.id == job,
                    TranscodingJob.process_id == old.pid,
                    TranscodingJob.status == TranscodingJobStatus.RUNNING,
                    TranscodingJob.playback_generation == buffer.generation,
                    TranscodingJob.session_id == buffer.session_id,
                    owned,
                )
                .values(process_id=replacement.pid, ffmpeg_command=shlex.join(cmd))
                .returning(TranscodingJob.id)
            )
            if (
                not claimed
                or lease.stopping
                or self._active_jobs.get(job) is not old
                or (
                    not retry
                    and (
                        old.returncode is not None
                        or self.hw_accel.selected_device != "auto"
                        or not splice
                        or not buffer.can_switch(splice.boundary)
                    )
                )
            ):
                raise ValueError("Obsolete replacement")
            if splice:
                if not retry:
                    # Only freeze after probing, staging, validation and acquiring the DB write lock.
                    buffer.moving = True
                    if not buffer.paused:
                        pause_encoder(old, True)
                        buffer.paused = True
                        await asyncio.sleep(0.05)
                    if (
                        old.returncode is not None
                        or lease.stopping
                        or not buffer.can_switch(splice.boundary)
                        or splice.public.read_text() != splice.prefix
                        or replacement.returncode not in (None, 0)
                    ):
                        raise ValueError("Unsafe handoff boundary")
                splice.publish()
            try:
                await session.commit()
            except BaseException:
                if splice:
                    public = splice.public
                    tmp = public.with_suffix(".rollback")
                    tmp.write_text(splice.prefix)
                    tmp.replace(public)
                raise

    async def _validate_replacement(
        self, lease: Lease, splice: Splice, replacement: asyncio.subprocess.Process
    ) -> None:
        async with asyncio.timeout(12):
            reserve = 2 if lease.target and lease.target.reason == "overload" else 1
            while True:
                if lease.stopping:
                    raise ValueError("Playback stopped")
                if await is_playlist_ready(splice.playlist) and await asyncio.to_thread(splice.verify, reserve=reserve):
                    break
                if replacement.returncode is not None:
                    raise ValueError("Replacement ended early")
                await asyncio.sleep(0.1)
        if replacement.returncode not in (None, 0):
            raise ValueError("Replacement failed")

    async def _replace(
        self,
        job: str,
        lease: Lease,
        choice: Choice,
        old: asyncio.subprocess.Process,
        duration: float | None,
        *,
        retry: bool = False,
    ) -> bool:
        buffer = self._playback_buffers.get(job)
        if not buffer or lease.stopping:
            return False
        lease.target = choice
        replacement = None
        splice = None
        committed = False
        original = lease.choice
        public = Path(lease.options.playlist_path)
        try:
            options = lease.options
            if await asyncio.to_thread(public.exists):
                splice = await asyncio.to_thread(Splice.prepare, options, self.ffmpeg_path)
                options = splice.options
                if not retry and choice.reason != "overload" and splice.boundary - buffer.position < 16:
                    raise ValueError("Insufficient published buffer")
            elif not retry:
                raise ValueError("No public playlist")
            cmd = self.scheduler.command(choice, options)
            if splice:
                cmd[cmd.index("-start_number") + 1] = str(splice.number)
            replacement = await asyncio.create_subprocess_exec(
                *cmd, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE
            )
            if splice:
                await self._validate_replacement(lease, splice, replacement)
            await self._claim_replacement(job, lease, buffer, old, replacement, cmd, splice, retry)
            self._active_jobs[job] = replacement
            self.scheduler.released(original)
            lease.choice = choice
            lease.speed = lease.slow_since = None
            lease.samples.clear()
            lease.measured_at = 0
            lease.since = monotonic()
            lease.cooldown = lease.since + 90
            buffer.paused = False
            buffer.ready = bool(splice)
            self.scheduler.record(job, choice, choice.reason, original.id)
            committed = True
            if not retry:
                with contextlib.suppress(ProcessLookupError):
                    old.kill()
            self._track(asyncio.create_task(self._monitor_progress(job, replacement, duration, splice)))
            if splice:
                self.scheduler.confirm(job)
            else:
                self._track(
                    asyncio.create_task(
                        self._watch_playlist_startup(job, replacement, public, HLS_PLAYLIST_STARTUP_TIMEOUT)
                    )
                )
            return True
        except Exception:
            logger.exception("Aborting FFmpeg replacement for %s", job)
            if self.scheduler.jobs.get(job) is lease:
                self.scheduler.record(job, choice, "rollback", original.id)
            lease.cooldown = monotonic() + 90
            return False
        finally:
            lease.target = None
            frozen = buffer.moving
            buffer.moving = False
            if not committed:
                if frozen and not retry and buffer.paused and old.returncode is None:
                    resume_before_stop(old)
                    buffer.paused = False
                    buffer.reconcile(old)
                if replacement:
                    await self._discard_replacement(replacement)
                if splice:
                    await asyncio.to_thread(remove_output_path, str(splice.playlist.parent))

    @staticmethod
    async def _discard_replacement(process: asyncio.subprocess.Process) -> None:
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
        await process.communicate()

    async def _recover(self, job: str, process: asyncio.subprocess.Process, duration: float | None, error: str) -> bool:
        lease = self.scheduler.jobs.get(job) if hasattr(self, "scheduler") else None
        if not lease or not lease.choice.device or lease.stopping:
            return False
        async with lease.lock:
            if lease.stopping or self._active_jobs.get(job) is not process:
                return False
            self.scheduler.reject(job, lease.choice, error)
            lease.failures += 1
            candidate = (
                self.scheduler.pick(lease.options, ignore=job) if lease.failures <= 4 else Choice(reason="failure")
            )
            if await self._replace(job, lease, candidate, process, duration, retry=True):
                return True
            if candidate.device and not lease.stopping:
                return await self._replace(job, lease, Choice(reason="failure"), process, duration, retry=True)
        return False

    async def _stop_process(self, process: asyncio.subprocess.Process) -> None:
        """Reap FFmpeg even when its control pipe closed or it ignores quit."""
        resume_before_stop(process)
        if process.returncode is None:
            try:
                if process.stdin and not process.stdin.is_closing():
                    process.stdin.write(b"q\n")
                    await process.stdin.drain()
                    process.stdin.close()
                else:
                    process.terminate()
            except BrokenPipeError, ConnectionResetError:
                if process.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        process.terminate()
            except ProcessLookupError:
                pass

        try:
            await asyncio.wait_for(process.wait(), timeout=5.0)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            await process.wait()

    _next_pressure_cleanup: float = 0

    @cached_property
    def _cleanup_lock(self) -> asyncio.Lock:
        return asyncio.Lock()

    async def cleanup_if_needed(self) -> int:
        """Share the same cleanup and viewer lease between startup, monitoring and scheduled runs."""
        if monotonic() < self._next_pressure_cleanup:
            return 0
        try:
            reason = await asyncio.to_thread(resource_pressure, self.temp_dir)
            if not reason:
                return 0
            async with self._cleanup_lock:
                if monotonic() < self._next_pressure_cleanup:
                    return 0
                count = await self._sweep()
                if count:
                    logger.info("Low %s triggered cleanup of %d transcodes", reason, count)
                return count
        except Exception:
            logger.exception("Could not check or relieve transcode resource pressure")
            return 0

    async def cleanup_transcode_files(self) -> int:
        async with self._cleanup_lock:
            return await self._sweep()

    async def _sweep(self) -> int:
        try:
            return await self._cleanup_expired_jobs()
        finally:
            self._next_pressure_cleanup = monotonic() + 60

    async def _cleanup_expired_jobs(self) -> int:
        """Atomically claim expired jobs before stopping them outside a transaction."""
        cleanup_count = 0
        cutoff = datetime.now(UTC) - STALE_RUNNING_JOB_AFTER
        eligible = (
            TranscodingJob.output_path.isnot(None),
            or_(
                TranscodingJob.status.in_([
                    TranscodingJobStatus.FAILED,
                    TranscodingJobStatus.CANCELLED,
                    TranscodingJobStatus.STOPPING,
                ]),
                TranscodingJob.last_accessed_at < cutoff,
                TranscodingJob.last_accessed_at.is_(None),
            ),
        )
        async with async_session_maker() as session:
            job_ids = list(await session.scalars(select(TranscodingJob.id).where(*eligible)))

        for job_id in job_ids:
            # The preceding encoder can take seconds to stop. Recheck the current
            # lease atomically, not the snapshot taken at the start of this sweep.
            async with async_session_maker() as session:
                job = await session.scalar(
                    update(TranscodingJob)
                    .where(TranscodingJob.id == job_id, *eligible)
                    .values(status=TranscodingJobStatus.STOPPING)
                    .returning(TranscodingJob)
                    .execution_options(populate_existing=True, synchronize_session=False)
                )
                await session.commit()
            if job is None:
                continue

            try:
                process = getattr(self, "_active_jobs", {}).get(job_id)
                if process:
                    await self._stop_owned(job_id, process)
                elif job.process_id and not await asyncio.to_thread(terminate_process, job.process_id, job.output_path):
                    raise RuntimeError("Persisted FFmpeg process did not stop")
                await asyncio.to_thread(remove_output_path, job.output_path)
                async with async_session_maker() as session:
                    await session.execute(delete(TranscodingJob).where(TranscodingJob.id == job_id))
                    await session.commit()
                cleanup_count += 1
            except Exception:
                # Retain STOPPING and its paths/PID so the next sweep can retry.
                logger.exception("Failed to clean up transcoding job %s; will retry", job_id)

        if cleanup_count:
            logger.info("Cleaned up %s transcoding jobs and their files", cleanup_count)
        return cleanup_count

    async def cleanup_stalled_jobs(self) -> int:
        """Reap prior server encoders before deleting their persisted files/rows."""
        cleanup_count = 0
        async with async_session_maker() as session:
            result = await session.execute(select(TranscodingJob).where(TranscodingJob.output_path.isnot(None)))
            jobs = result.scalars().all()
        for job in jobs:
            process = getattr(self, "_active_jobs", {}).get(job.id)
            if process is not None:
                await self._stop_owned(job.id, process)
            elif job.process_id and not await asyncio.to_thread(terminate_process, job.process_id, job.output_path):
                logger.warning("Keeping job %s because its persisted encoder could not be stopped", job.id)
                continue
            await asyncio.to_thread(remove_output_path, job.output_path)
            async with async_session_maker() as session:
                await session.execute(delete(TranscodingJob).where(TranscodingJob.id == job.id))
                await session.commit()
            cleanup_count += 1
        if cleanup_count:
            logger.info("Cleaned up %s stalled transcoding jobs", cleanup_count)
        return cleanup_count

    async def get_job_status(self, job_id: str) -> TranscodingJob | None:
        """Get current status of a transcoding job."""
        async with async_session_maker() as session:
            result = await session.execute(select(TranscodingJob).where(TranscodingJob.id == job_id))
            return result.scalar_one_or_none()

    async def extract_subtitle_to_webvtt(
        self,
        media_file_path: str,
        subtitle_stream_index: int,
        output_path: str,
    ) -> bool:
        """Extract a subtitle stream to WebVTT format."""
        return await extract_subtitle_to_webvtt(
            self.ffmpeg_path,
            media_file_path,
            subtitle_stream_index,
            output_path,
        )

    async def _prepare_job_paths(self, job_id: str, hls_segment_type: str = "mpegts") -> tuple[Path, Path, str]:
        await self.cleanup_if_needed()
        job_dir = self.temp_dir / job_id
        job_dir.mkdir(parents=True, exist_ok=True, mode=0o755)
        job_dir.chmod(0o755)
        playlist_path = job_dir / "playlist.m3u8"
        segment_extension = "m4s" if hls_segment_type == "fmp4" else "ts"
        return job_dir, playlist_path, str(job_dir / f"segment_%03d.{segment_extension}")

    def _copy_hls_segment_type(self, media_file: MediaFile, video_stream_index: int | None = None) -> str:
        video_codec = (self._source_video_codec(media_file, video_stream_index) or "").lower()
        return "fmp4" if video_codec in {"hevc", "h265", "av1", "vp9"} else "mpegts"

    def _source_video_codec(self, media_file: MediaFile, video_stream_index: int | None = None) -> str | None:
        track = select_video_track(media_file, video_stream_index)
        return track.codec if track is not None else media_file.codec

    def _source_video_frame_rate(self, media_file: MediaFile, video_stream_index: int | None = None) -> float | None:
        track = select_video_track(media_file, video_stream_index)
        return track.fps if track is not None else None

    def _subtitle_burn_options(
        self,
        media_file: MediaFile,
        subtitle_stream_index: int | None,
    ) -> tuple[bool, bool]:
        if subtitle_stream_index is None or not media_file.subtitle_tracks:
            return False, False

        for track in media_file.subtitle_tracks:
            if track.stream_index != subtitle_stream_index or not track.codec:
                continue

            codec = track.codec.lower()
            if codec in IMAGE_SUBTITLE_CODECS:
                logger.info("Burning image subtitle stream %s (%s)", subtitle_stream_index, codec)
                return True, True
            if codec in TEXT_SUBTITLE_CODECS:
                logger.info("Burning text subtitle stream %s (%s)", subtitle_stream_index, codec)
                return True, False

        logger.warning("Requested subtitle stream %s is not burnable", subtitle_stream_index)
        return False, False

    async def _mark_job_running(
        self,
        job_id: str,
        cmd: list[str],
        job_dir: Path,
        playlist_path: Path,
        session_id: str | None,
        client_ip: str | None,
        user_agent: str | None,
        **settings: Any,
    ) -> None:
        values = {
            "status": TranscodingJobStatus.RUNNING,
            "started_at": datetime.now(UTC),
            "last_accessed_at": datetime.now(UTC),
            "ffmpeg_command": shlex.join(cmd),
            "output_path": str(job_dir),
            "playlist_path": str(playlist_path),
            "session_id": session_id,
            "client_ip": client_ip,
            "user_agent": user_agent,
            **settings,
        }
        async with async_session_maker() as session:
            started_id = await session.scalar(
                update(TranscodingJob)
                .where(TranscodingJob.id == job_id, TranscodingJob.status == TranscodingJobStatus.PENDING)
                .values(**values)
                .returning(TranscodingJob.id)
            )
            await session.commit()
            if started_id is None:
                await asyncio.to_thread(remove_output_path, str(job_dir))
                raise HTTPException(status_code=410, detail="Transcoding job was cancelled before startup")

    async def _launch_ffmpeg(
        self,
        job_id: str,
        total_duration: float | None,
        cmd: list[str],
        playlist_path: Path,
        playlist_timeout: float,
        operation: str,
    ) -> str:
        process: asyncio.subprocess.Process | None = None
        try:
            logger.info("Starting ffmpeg job %s: %s", job_id, " ".join(cmd))
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.PIPE,
                stdin=asyncio.subprocess.PIPE,
            )
            video = hasattr(self, "scheduler") and job_id in self.scheduler.jobs
            if not video:
                await self._ensure_process_running(job_id, process, playlist_path)
            self._active_jobs[job_id] = process
            await self._set_process_id(job_id, process.pid)
            await self._register_playback_buffer(job_id)

            self._track(asyncio.create_task(self._monitor_progress(job_id, process, total_duration)))

            self._track(
                asyncio.create_task(self._watch_playlist_startup(job_id, process, playlist_path, playlist_timeout))
            )
            if video:
                self._track(asyncio.create_task(self._balance(job_id, total_duration)))
            return str(playlist_path)
        except BaseException as exc:
            # HTTP disconnect/task cancellation and a failed DB write after spawn
            # must not leave an unmonitored encoder behind.
            if process is not None:
                if process.returncode is None:
                    with contextlib.suppress(ProcessLookupError):
                        process.kill()
                await process.communicate()
            self._active_jobs.pop(job_id, None)
            if isinstance(exc, asyncio.CancelledError):
                output_path = await self._set_terminal_status(job_id, TranscodingJobStatus.CANCELLED)
                await asyncio.to_thread(remove_output_path, output_path)
                raise
            await self._mark_job_failed(job_id, str(exc))
            if isinstance(exc, HTTPException):
                raise
            if not isinstance(exc, Exception):
                raise
            logger.error("Failed to start %s job %s: %s", operation, job_id, exc)
            raise HTTPException(status_code=500, detail=f"Failed to start {operation}: {exc}") from exc

    async def _ensure_process_running(
        self, job_id: str, process: asyncio.subprocess.Process, playlist_path: Path
    ) -> None:
        try:
            async with asyncio.timeout(0.1):
                while process.returncode is None:
                    if await is_playlist_ready(playlist_path):
                        return
                    await asyncio.sleep(0.02)
        except TimeoutError:
            logger.info("FFmpeg process %s started successfully for job %s", process.pid, job_id)
            return

        if process.returncode == 0:
            # A short remux can finish before the initial liveness check.
            # Leave stderr for the normal monitor, which will mark the job completed.
            return

        stderr = await process.stderr.read() if process.stderr else b""
        stderr_text = stderr.decode("utf-8", errors="ignore")
        logger.error("FFmpeg job %s exited immediately with code %s: %s", job_id, process.returncode, stderr_text)
        raise RuntimeError(f"FFmpeg exited immediately with code {process.returncode}: {stderr_text}")

    async def _watch_playlist_startup(
        self,
        job_id: str,
        process: asyncio.subprocess.Process,
        playlist_path: Path,
        timeout_seconds: float,
    ) -> None:
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        while asyncio.get_running_loop().time() < deadline:
            if await is_playlist_ready(playlist_path):
                if getattr(self, "_active_jobs", {}).get(job_id) is not process:
                    return
                if hasattr(self, "scheduler") and job_id in self.scheduler.jobs:
                    self.scheduler.confirm(job_id)
                if buffer := getattr(self, "_playback_buffers", {}).get(job_id):
                    buffer.ready = True
                    buffer.reconcile(process)
                return
            if process.returncode is not None:
                return
            await asyncio.sleep(0.1)

        if process.returncode is None:
            message = f"FFmpeg did not create an HLS playlist within {int(timeout_seconds)} seconds"
            logger.error("%s for job %s at %s", message, job_id, playlist_path)
            if hasattr(self, "scheduler") and (lease := self.scheduler.jobs.get(job_id)) and lease.choice.device:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                return
            try:
                await self._mark_job_failed(job_id, message)
            finally:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()

    async def _consume_progress(
        self,
        job_id: str,
        process: asyncio.subprocess.Process,
        total_duration: float | None,
        splice: Splice | None,
        stderr_lines: deque[str],
    ) -> dict[str, Any] | None:
        last_persisted = 0.0
        latest_progress: dict[str, Any] | None = None
        job_start_time = await self._get_job_start_time(job_id)
        if process.stderr:
            async for line in read_process_messages(process.stderr):
                if self._active_jobs.get(job_id) is not process:
                    continue
                stderr_lines.append(line)
                if progress_data := self._parse_ffmpeg_progress(line, total_duration, job_start_time):
                    if splice and not self._playback_buffers[job_id].moving:
                        splice.publish()
                    latest_progress = progress_data
                    changed = self._regulate_playback_buffer(job_id, process, progress_data)
                    now = asyncio.get_running_loop().time()
                    if changed or now - last_persisted >= 1.0:
                        await self._update_job_progress(job_id, progress_data)
                        last_persisted = now

        return latest_progress

    async def _monitor_progress(
        self,
        job_id: str,
        process: asyncio.subprocess.Process,
        total_duration: float | None,
        splice: Splice | None = None,
    ) -> None:
        stderr_lines: deque[str] = deque(maxlen=100)
        try:
            latest_progress = await self._consume_progress(job_id, process, total_duration, splice, stderr_lines)
            if self._active_jobs.get(job_id) is not process:
                await process.wait()
                return
            if splice:
                splice.publish()
            if latest_progress:
                await self._update_job_progress(job_id, latest_progress)
            await process.wait()
            if await self._job_has_status(job_id, TranscodingJobStatus.CANCELLED):
                return
            if await self._job_has_status(job_id, TranscodingJobStatus.FAILED):
                return
            if process.returncode == 0:
                await self._mark_job_completed(job_id)
            else:
                if await self._recover(job_id, process, total_duration, "\n".join(stderr_lines)):
                    return
                summary = self._summarize_stderr(process.returncode, list(stderr_lines))
                logger.error("FFmpeg job %s failed: %s", job_id, summary)
                await self._mark_job_failed(job_id, summary)
        except asyncio.CancelledError:
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
            await process.communicate()
            raise
        except Exception as exc:
            logger.exception("Progress monitoring failed for FFmpeg job %s", job_id)
            # Without a stderr consumer FFmpeg can block forever on its pipe.
            # Reap it before DB error handling, which can itself fail.
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
            await process.communicate()
            await self._mark_job_failed(job_id, f"Progress monitoring failed: {exc}")
        finally:
            if self._active_jobs.get(job_id) is process:
                self._active_jobs.pop(job_id, None)
                getattr(self, "_playback_buffers", {}).pop(job_id, None)
                self._release(job_id)

    async def _register_playback_buffer(self, job_id: str) -> None:
        async with async_session_maker() as session:
            job = await session.get(TranscodingJob, job_id)
            if job is None:
                return
            if not job.session_id:
                if job.id.startswith("prepare-"):
                    self._playback_buffers[job_id] = PlaybackBuffer(
                        session_id="",
                        start_time=job.start_time or 0,
                        position=job.start_time or 0,
                        high_water=10,
                        low_water=0,
                        ready=False,
                    )
                return
            playback = await session.get(PlaybackSession, job.session_id)
            if playback is None:
                return
            high_water = max(30.0, _float_from_env("FERELIX_TRANSCODE_AHEAD_SECONDS", 120.0))
            self._playback_buffers[job_id] = PlaybackBuffer(
                session_id=job.session_id,
                generation=job.playback_generation,
                start_time=job.start_time or 0.0,
                position=job.start_time if job.start_time is not None else playback.position_seconds,
                high_water=high_water,
                low_water=high_water / 2,
                ready=False,
            )

    def adopt_preparation(self, job_id: str, session_id: str, generation: int) -> None:
        buffer = self._playback_buffers.get(job_id)
        if buffer is None:
            return
        buffer.session_id = session_id
        buffer.generation = generation
        buffer.high_water = max(30.0, _float_from_env("FERELIX_TRANSCODE_AHEAD_SECONDS", 120.0))
        buffer.low_water = buffer.high_water / 2
        if buffer.paused and (process := self._active_jobs.get(job_id)):
            resume_before_stop(process)
            buffer.paused = False

    @property
    def busy(self) -> bool:
        return bool(self._active_jobs)

    def update_playback_position(self, session_id: str, position: float, generation: int) -> None:
        for job_id, buffer in getattr(self, "_playback_buffers", {}).items():
            if buffer.session_id == session_id and buffer.generation == generation:
                buffer.position = max(position, 0.0)
                buffer.position_at = monotonic()
                if hasattr(self, "scheduler"):
                    self.scheduler.observe_buffer(
                        job_id, buffer.position, buffer.ahead_seconds, buffer.paused or buffer.moving
                    )
                if process := self._active_jobs.get(job_id):
                    buffer.reconcile(process)

    def throttle_status(self, job_id: str) -> dict[str, Any]:
        buffer = getattr(self, "_playback_buffers", {}).get(job_id)
        return {
            "is_throttled": buffer.paused if buffer else False,
            "encoded_ahead_seconds": buffer.ahead_seconds if buffer else None,
        }

    def _regulate_playback_buffer(
        self, job_id: str, process: asyncio.subprocess.Process, progress: dict[str, Any]
    ) -> bool:
        buffer = getattr(self, "_playback_buffers", {}).get(job_id)
        if buffer is None:
            return False
        buffer.encoded_duration = progress.get("transcoded_duration", buffer.encoded_duration)
        if hasattr(self, "scheduler"):
            self.scheduler.progress(job_id, buffer.encoded_duration, buffer.paused or buffer.moving)
        changed = buffer.reconcile(process)
        progress.update(self.throttle_status(job_id))
        return changed

    def _parse_ffmpeg_progress(
        self,
        line: str,
        total_duration: float | None,
        job_start_time: float | None,
    ) -> dict[str, Any] | None:
        if "frame=" not in line or "time=" not in line:
            return None

        progress: dict[str, Any] = {}
        if match := self.progress_patterns["frame"].search(line):
            progress["frame"] = int(match.group(1))
        if match := self.progress_patterns["fps"].search(line):
            progress["current_fps"] = float(match.group(1))
        if match := self.progress_patterns["bitrate"].search(line):
            progress["current_bitrate"] = int(float(match.group(1)) * 1000)

        if match := self.progress_patterns["time"].search(line):
            hours, minutes, seconds = match.groups()
            current_seconds = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
            if job_start_time is not None:
                current_seconds = max(0.0, current_seconds - float(job_start_time))

            progress["transcoded_duration"] = current_seconds
            if total_duration and total_duration > 0:
                progress["progress_percent"] = min(100.0, (current_seconds / total_duration) * 100)

        return progress or None

    async def _get_job_start_time(self, job_id: str) -> float | None:
        try:
            async with async_session_maker() as session:
                result = await session.execute(select(TranscodingJob.start_time).where(TranscodingJob.id == job_id))
                return result.scalar_one_or_none()
        except Exception:
            logger.debug("Could not retrieve start time for job %s", job_id, exc_info=True)
            return None

    async def _update_job_progress(self, job_id: str, progress_data: dict[str, Any]) -> None:
        async with async_session_maker() as session:
            await session.execute(
                update(TranscodingJob)
                .where(TranscodingJob.id == job_id)
                .values(
                    progress_percent=progress_data.get("progress_percent"),
                    transcoded_duration=progress_data.get("transcoded_duration"),
                    current_fps=progress_data.get("current_fps"),
                    current_bitrate=progress_data.get("current_bitrate"),
                    **{
                        key: progress_data[key]
                        for key in ("is_throttled", "encoded_ahead_seconds")
                        if key in progress_data
                    },
                )
            )
            await session.commit()

    async def _mark_job_completed(self, job_id: str) -> None:
        async with async_session_maker() as session:
            await session.execute(
                update(TranscodingJob)
                .where(
                    TranscodingJob.id == job_id,
                    TranscodingJob.status == TranscodingJobStatus.RUNNING,
                )
                .values(
                    status=TranscodingJobStatus.COMPLETED,
                    completed_at=datetime.now(UTC),
                    progress_percent=100.0,
                )
            )
            await session.commit()

    async def _mark_job_failed(self, job_id: str, error_message: str) -> None:
        async with async_session_maker() as session:
            await session.execute(
                update(TranscodingJob)
                .where(
                    TranscodingJob.id == job_id,
                    TranscodingJob.status.in_([TranscodingJobStatus.PENDING, TranscodingJobStatus.RUNNING]),
                )
                .values(
                    status=TranscodingJobStatus.FAILED,
                    error_message=error_message,
                    completed_at=datetime.now(UTC),
                )
            )
            await session.commit()

    async def _set_process_id(self, job_id: str, process_id: int | None) -> None:
        async with async_session_maker() as session:
            running_id = await session.scalar(
                update(TranscodingJob)
                .where(TranscodingJob.id == job_id, TranscodingJob.status == TranscodingJobStatus.RUNNING)
                .values(process_id=process_id)
                .returning(TranscodingJob.id)
            )
            await session.commit()
            if running_id is None:
                raise HTTPException(status_code=410, detail="Transcoding job was cancelled during startup")

    async def _set_terminal_status(self, job_id: str, status: TranscodingJobStatus) -> str | None:
        async with async_session_maker() as session:
            result = await session.execute(select(TranscodingJob.output_path).where(TranscodingJob.id == job_id))
            output_path = result.scalar_one_or_none()
            await session.execute(
                update(TranscodingJob)
                .where(TranscodingJob.id == job_id)
                .values(status=status, completed_at=datetime.now(UTC))
            )
            await session.commit()
            return output_path

    async def _cancel_persisted_job(self, job_id: str, terminate_by_pid: bool) -> tuple[bool, str | None]:
        async with async_session_maker() as session:
            job = await session.get(TranscodingJob, job_id)
            if not job:
                return False, None

            if (
                terminate_by_pid
                and job.process_id
                and not await asyncio.to_thread(terminate_process, job.process_id, job.output_path)
            ):
                return False, job.output_path

            output_path = job.output_path
            job.status = TranscodingJobStatus.CANCELLED
            job.completed_at = datetime.now(UTC)
            await session.commit()
            return True, output_path

    async def _job_has_status(self, job_id: str, status: TranscodingJobStatus) -> bool:
        async with async_session_maker() as session:
            result = await session.execute(select(TranscodingJob.status).where(TranscodingJob.id == job_id))
            return result.scalar_one_or_none() == status

    def _summarize_stderr(self, returncode: int | None, stderr_lines: list[str]) -> str:
        if not stderr_lines:
            return f"FFmpeg exited with code {returncode}: No error output captured"

        error_lines: list[str] = []
        capture_errors = False
        for line in stderr_lines:
            if any(marker in line.lower() for marker in ["error", "failed", "invalid", "unable", "could not"]):
                capture_errors = True
            if capture_errors:
                error_lines.append(line)

        output = "\n".join(error_lines[-30:] if error_lines else stderr_lines[-20:])
        return f"FFmpeg exited with code {returncode}: {output}"


_transcoder: FFmpegTranscoder | None = None


def get_transcoder() -> FFmpegTranscoder:
    """Get the global transcoder instance."""
    global _transcoder
    if _transcoder is None:
        _transcoder = FFmpegTranscoder()
    return _transcoder


async def monitor_transcode_resources() -> None:
    while True:
        await asyncio.sleep(30)
        if _transcoder is not None:
            await _transcoder.cleanup_if_needed()
