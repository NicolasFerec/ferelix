"""One disposable, sessionless HLS job per server. Never authorize media here."""

import asyncio
import logging
import uuid
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import select, update

from app.models import MediaFile, PlaybackSession, Settings, TranscodingJob
from app.models.playback import PlayMethod, StreamInfo
from app.models.transcoding import TranscodingJobStatus
from app.services.playback_session import ClientContext, HlsStartOptions, PlaybackSessionService, hls_options
from app.services.stream_builder import select_audio_track, select_video_track
from app.services.transcoder import FFmpegTranscoder

logger = logging.getLogger(__name__)


def read_start(path: Path, position: float, duration: float | None) -> None:
    # Populate the OS page cache without retaining media in the API worker.
    # A proportional offset is only a hint for VBR files. The player still seeks normally.
    with path.open("rb") as source:
        source.read(512 * 1024)
        if position and duration and duration > 0:
            source.seek(max(0, int(path.stat().st_size * min(1, position / duration)) - 1024 * 1024))
        source.read(4 * 1024 * 1024)


def signature(file: MediaFile, options: HlsStartOptions) -> tuple:
    return (
        file.id,
        file.file_path,
        file.file_size,
        file.file_modified_at,
        file.updated_at,
        tuple(sorted((track.stream_index, track.color_space, track.color_transfer) for track in file.video_tracks)),
        replace(options, playback_session_id="", playback_generation=0, start_time=options.start_time or 0),
    )


@dataclass
class Pending:
    owner: tuple[int, str]
    token: str
    job: str
    key: tuple
    encoder: FFmpegTranscoder
    expiry: asyncio.TimerHandle


class Preparations:
    def __init__(self) -> None:
        self.pending: Pending | None = None
        self.lock = asyncio.Lock()
        self.reading = False
        self.cleanups: set[asyncio.Task] = set()

    def schedule(self, seconds: int, job: str) -> asyncio.TimerHandle:
        def expire():
            task = asyncio.create_task(self.discard(job))
            self.cleanups.add(task)
            task.add_done_callback(self.cleanups.discard)

        return asyncio.get_running_loop().call_later(seconds, expire)

    async def discard(self, job: str) -> None:
        async with self.lock:
            if self.pending and self.pending.job == job:
                await self.stop()

    async def stop(self) -> None:
        pending = self.pending
        if pending:
            self.pending = None
            pending.expiry.cancel()
            await pending.encoder.stop_job(pending.job)

    async def leave(self, owner: tuple[int, str], token: str) -> None:
        async with self.lock:
            pending = self.pending
            if pending and pending.owner == owner and pending.token == token:
                # The detail view also unmounts while the player is starting.
                pending.expiry.cancel()
                pending.expiry = self.schedule(15, pending.job)

    async def prepare(
        self,
        service: PlaybackSessionService,
        owner: tuple[int, str],
        token: str,
        file: MediaFile,
        info: StreamInfo | None,
        start: float,
    ) -> None:
        if self.lock.locked() or self.reading:
            return
        encoder = service.transcoder
        session = service.session
        async with self.lock:
            if self.pending:
                if self.pending.owner != owner:
                    return
                await self.stop()
            if (
                info is not None
                and info.PlayMethod not in (PlayMethod.DIRECT_PLAY, PlayMethod.NONE)
                and not encoder.busy
            ):
                options = hls_options(info, "", 0, start)
                video = select_video_track(file, options.video_stream_index)
                audio = select_audio_track(file, options.audio_stream_index)
                options.video_stream_index = video.stream_index if video else None
                options.audio_stream_index = audio.stream_index if audio else None
                if options.video_codec != "copy":
                    await service.repair_hdr(file, options)
                    await service._sync_hardware_device()
                    await session.commit()
                    if encoder.hw_accel.selected_device != "software":
                        await encoder.wait_for_hardware()
                if encoder.busy:
                    return
                job = "prepare-" + str(uuid.uuid4())
                self.pending = Pending(owner, token, job, signature(file, options), encoder, self.schedule(90, job))
                try:
                    await service.launch(file, options, ClientContext(), job)
                except BaseException:
                    await self.stop()
                    raise
                return
        self.reading = True
        try:
            await asyncio.to_thread(read_start, Path(file.file_path), start, file.duration)
        except OSError:
            logger.debug("Unable to prime file %s", file.id)
        finally:
            self.reading = False

    async def claim(
        self,
        service: PlaybackSessionService,
        playback: PlaybackSession,
        file: MediaFile,
        options: HlsStartOptions,
        client: ClientContext,
    ) -> TranscodingJob | None:
        async with self.lock:
            pending = self.pending
            if not pending:
                return None
            session = service.session
            if pending.owner == (playback.user_id, playback.device_session_id) and pending.key == signature(
                file, options
            ):
                settings = await session.get(Settings, 1, populate_existing=True)
                if settings is None or settings.playback_preload == "transcode":
                    adopted = await session.scalar(
                        update(TranscodingJob)
                        .where(
                            TranscodingJob.id == pending.job,
                            TranscodingJob.session_id.is_(None),
                            TranscodingJob.status.in_([TranscodingJobStatus.RUNNING, TranscodingJobStatus.COMPLETED]),
                            select(PlaybackSession.id)
                            .where(
                                PlaybackSession.id == playback.id,
                                PlaybackSession.status == "active",
                                PlaybackSession.playback_generation == options.playback_generation,
                            )
                            .exists(),
                        )
                        .values(
                            session_id=playback.id,
                            playback_generation=options.playback_generation,
                            client_ip=client.client_ip,
                            user_agent=client.user_agent,
                            is_throttled=False,
                        )
                        .returning(TranscodingJob)
                    )
                    await session.commit()
                    if adopted:
                        self.pending = None
                        pending.expiry.cancel()
                        pending.encoder.adopt_preparation(pending.job, playback.id, options.playback_generation)
                        logger.info("Reused prepared HLS job %s for media %s", pending.job, file.id)
                        return adopted
            logger.info("Discarding HLS preparation %s: session, source, options or job no longer match", pending.job)
            await session.commit()
            await self.stop()
            return None


preparations = Preparations()
