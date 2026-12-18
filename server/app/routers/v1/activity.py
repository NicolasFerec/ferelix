"""Authenticated activity stream and HTTP fallback for non-upgrading proxies."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker, get_session
from app.dependencies import get_current_active_user, get_current_user
from app.models import MediaFile, MediaItem, MediaItemFile, PlaybackSession, User
from app.services.activity import ActivitySnapshot, snapshot
from app.services.catalogue import visible_media_filter
from app.services.item_catalogue import visible_item_filter

router = APIRouter(prefix="/api/v1/activity", tags=["activity"])


async def _visible(data: ActivitySnapshot, session: AsyncSession, admin: bool) -> ActivitySnapshot:
    if admin:
        data.stream_count = (
            await session.scalar(select(func.count(PlaybackSession.id)).where(PlaybackSession.active_filter())) or 0
        )
    if data.file_ids:
        data.file_ids = list(
            await session.scalars(select(MediaFile.id).where(MediaFile.id.in_(data.file_ids), visible_media_filter()))
        )
        if data.file_ids:
            data.item_ids.extend(
                await session.scalars(
                    select(MediaItemFile.item_id).where(MediaItemFile.media_file_id.in_(data.file_ids))
                )
            )
    if data.item_ids:
        rows = (
            await session.execute(
                select(MediaItem.id, MediaItem.parent_id, MediaItem.series_id, MediaItem.collection_id).where(
                    MediaItem.id.in_(data.item_ids), visible_item_filter()
                )
            )
        ).all()
        visible = {row.id for row in rows}
        ancestors = {identifier for row in rows for identifier in row[1:] if identifier is not None} - visible
        if ancestors:
            visible.update(
                await session.scalars(select(MediaItem.id).where(MediaItem.id.in_(ancestors), visible_item_filter()))
            )
        data.item_ids = sorted(visible)
    return data


@router.get("")
async def get_activity(
    user: Annotated[User, Depends(get_current_active_user)], session: Annotated[AsyncSession, Depends(get_session)]
) -> ActivitySnapshot:
    admin = user.is_admin and not session.info.get("viewer", False)
    return await _visible(snapshot(admin), session, admin)


@router.websocket("/live")
async def live_activity(socket: WebSocket) -> None:
    # Browsers cannot set Authorization on a WebSocket. Keep the token out of URLs and logs.
    await socket.accept()
    try:
        async with asyncio.timeout(5):
            token = await socket.receive_text()
        if not token or len(token) > 8192:
            await socket.close(code=4401)
            return
        clock = asyncio.get_running_loop()
        check_at = 0.0
        previous = None
        admin = False
        while True:
            heartbeat = clock.time() >= check_at
            # Coalesce bursts in memory. Idle sockets only touch SQL at the heartbeat.
            data = snapshot(admin)
            if heartbeat or data != previous:
                async with async_session_maker() as session:
                    user = get_current_active_user(await get_current_user(session, credentials=None, api_key=token))
                    allowed = user.is_admin and not session.info.get("viewer", False)
                    if admin != allowed:
                        admin = allowed
                        data = snapshot(admin)
                    visible = await _visible(data.model_copy(deep=True), session, admin)
                check_at = clock.time() + 15
                previous = data
                async with asyncio.timeout(5):
                    await socket.send_json(visible.model_dump())
            try:
                async with asyncio.timeout(0.4):
                    await socket.receive_text()
                await socket.close(code=1008)
                return
            except TimeoutError:
                continue
    except WebSocketDisconnect:
        return
    except HTTPException, ValueError, KeyError:
        await socket.close(code=4401)
    except TimeoutError:
        await socket.close(code=1008)
