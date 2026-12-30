"""Playback-scoped media credentials, renewed by the authenticated session heartbeat."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Query, Request
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import authenticate_playback_bearer, security
from app.models import PlaybackSession, PlaybackSessionStatus, TranscodingJob, User
from app.models.refresh_token import DeviceSession
from app.services.devices import stream_signal

MEDIA_ACCESS_IDLE_TIMEOUT = timedelta(minutes=10)


def issue_media_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_media_token(token)


def hash_media_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def session_is_live(playback: PlaybackSession) -> bool:
    heartbeat = playback.last_heartbeat_at
    if heartbeat.tzinfo is None:
        heartbeat = heartbeat.replace(tzinfo=UTC)
    return playback.status == PlaybackSessionStatus.ACTIVE and heartbeat > datetime.now(UTC) - MEDIA_ACCESS_IDLE_TIMEOUT


def staged_playback(ident: str) -> PlaybackSession | None:
    # The encoder imports the scanner, which also uses the session timeout.
    from app.services.playback_preload import preparations

    return preparations.staged(ident)


def owns_media_job(playback: PlaybackSession, job: TranscodingJob) -> bool:
    return job.session_id == playback.id or (
        job.session_id is None
        and playback is staged_playback(playback.id)
        and playback.transcoding_job_id == job.id
        and playback.media_file_id == job.media_file_id
    )


async def get_playback_media_session(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    session_id: Annotated[str, Query()],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(security)] = None,
    media_token: Annotated[str | None, Query()] = None,
) -> PlaybackSession:
    """Authorize only the media and HLS timelines owned by this active session.

    A stable opaque token allows native HLS/HTML video range requests to outlive
    an API access JWT. Its authority expires with the session's heartbeat lease;
    it cannot authenticate catalogue, account, session mutation or admin routes.
    """
    playback = staged_playback(session_id) or await session.get(PlaybackSession, session_id)
    if playback is None:
        raise HTTPException(status_code=404, detail="Playback session not found")
    user = await session.get(User, playback.user_id)
    if user is None or not user.is_active or playback.credentials_version != user.credentials_version:
        raise HTTPException(status_code=401, detail="Playback credentials have been revoked")

    if playback.device_session_id:
        # Retain the weakly registered event across the device check and all
        # subsequent awaits, including the first DirectPlay file lookup.
        request.state.stream_signal = stream_signal(playback.device_session_id)
        device = await session.get(DeviceSession, playback.device_session_id)
        if not device or device.revoked_at:
            raise HTTPException(401, "Session revoked")
    if media_token:
        authorized = bool(
            playback.media_token_hash
            and secrets.compare_digest(hash_media_token(media_token), playback.media_token_hash)
        )
    elif credentials:
        requesting_user = await authenticate_playback_bearer(session, credentials.credentials)
        authorized = requesting_user.id == playback.user_id and playback.device_session_id == session.info.get("sid")
    else:
        authorized = False
    if not authorized:
        raise HTTPException(status_code=404 if credentials else 401, detail="Invalid playback media credential")
    if not session_is_live(playback):
        raise HTTPException(status_code=410, detail="Playback session has ended or expired")

    media_id = request.path_params.get("media_id")
    if media_id is not None and int(media_id) != playback.media_file_id:
        raise HTTPException(status_code=404, detail="Media does not belong to this playback session")
    job_id = request.path_params.get("job_id")
    if (
        playback is staged_playback(session_id)
        and not job_id
        and playback.transcoding_job_id
        and request.url.path.startswith("/api/v1/stream/")
    ):
        raise HTTPException(404, "Invalid prepared source")
    if job_id is not None:
        job = await session.get(TranscodingJob, job_id)
        if job is None or not owns_media_job(playback, job):
            raise HTTPException(status_code=404, detail="Transcoding job not found")
    return playback


async def require_owned_playback_session(
    session: AsyncSession, session_id: str, media_id: int, user: User
) -> PlaybackSession:
    playback = await session.get(PlaybackSession, session_id)
    if playback is None or playback.user_id != user.id or playback.device_session_id != session.info.get("sid"):
        raise HTTPException(status_code=404, detail="Playback session not found")
    if playback.media_file_id != media_id:
        raise HTTPException(status_code=400, detail="Session belongs to another media file")
    if playback.credentials_version != user.credentials_version:
        raise HTTPException(status_code=401, detail="Playback credentials have been revoked")
    if playback.status != PlaybackSessionStatus.ACTIVE:
        raise HTTPException(status_code=410, detail="Playback session has ended")
    return playback
