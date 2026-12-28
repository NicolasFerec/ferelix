"""Reconcile playback priority after a pause, disconnect or server restart."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PlaybackSession, PlaybackSessionStatus
from app.services.scan_workers import video_budget


async def refresh_playback_priority(session: AsyncSession) -> None:
    revision = video_budget.playback_revision
    cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=45)
    active = await session.scalar(
        select(PlaybackSession.id)
        .where(
            PlaybackSession.status == PlaybackSessionStatus.ACTIVE,
            PlaybackSession.is_paused.is_(False) | PlaybackSession.is_buffering.is_(True),
            PlaybackSession.last_heartbeat_at >= cutoff,
        )
        .limit(1)
    )
    # A direct play or resume can commit while the query is in flight.
    if revision == video_budget.playback_revision:
        video_budget.playback(active is not None)
