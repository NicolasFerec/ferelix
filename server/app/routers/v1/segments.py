"""Authenticated profile preferences and administrator controls."""

from time import time
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import String, cast, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_current_active_user, require_admin
from app.models import Library, User
from app.models.segments import Analysis, AnalysisConfig, DetectionSettings, SkipPreferences, SkipProfile
from app.services.scan_workers import video_budget
from app.services.segments import queue

router = APIRouter(prefix="/api/v1", tags=["segments"])
DB = Annotated[AsyncSession, Depends(get_session)]
Viewer = Annotated[User, Depends(get_current_active_user)]
Admin = Annotated[User, Depends(require_admin)]


@router.get("/profile/skipping")
async def preferences(session: DB, user: Viewer) -> SkipPreferences:
    saved = await session.get(SkipProfile, user.id)
    return SkipPreferences.model_validate(saved.preferences) if saved else SkipPreferences()


@router.put("/profile/skipping")
async def save_preferences(body: SkipPreferences, session: DB, user: Viewer) -> SkipPreferences:
    await session.merge(SkipProfile(user_id=user.id, preferences=body.model_dump()))
    await session.commit()
    return body


class AnalysisStatus(BaseModel):
    config: AnalysisConfig
    libraries: dict[int, str]
    pending: int
    done: int
    errors: int
    found: dict[str, int]
    devices: list[str]
    playing: bool
    seconds: float
    last_error: str | None
    automatic_kinds: list[str]


@router.get("/dashboard/segments")
async def status(session: DB, _: Admin) -> AnalysisStatus:
    settings = await session.get(DetectionSettings, 1)
    cfg = AnalysisConfig.model_validate(settings.config) if settings else AnalysisConfig()
    totals = dict((await session.execute(select(Analysis.state, func.count()).group_by(Analysis.state))).all())
    found = dict(
        (
            await session.execute(
                select(Analysis.kind, func.count())
                .where(Analysis.state == "done", cast(Analysis.segments, String) != "[]")
                .group_by(Analysis.kind)
            )
        ).all()
    )
    return AnalysisStatus(
        config=cfg,
        libraries=dict((await session.execute(select(Library.id, Library.name).where(Library.enabled))).all()),
        pending=totals.get("pending", 0),
        done=totals.get("done", 0),
        errors=totals.get("error", 0),
        found=found,
        devices=list(queue.active.values()),
        playing=video_budget.playing,
        seconds=await session.scalar(select(func.sum(Analysis.elapsed))) or 0,
        last_error="FFmpeg · Chromaprint"
        if cfg.intros and cfg.enabled and queue.audio_unavailable
        else await session.scalar(select(Analysis.error).where(Analysis.state == "error").limit(1)),
        automatic_kinds=sorted(queue.AUTOMATIC_KINDS),
    )


@router.put("/dashboard/segments")
async def configure(
    body: AnalysisConfig,
    session: DB,
    _: Admin,
    action: Literal["save", "missing", "retry", "rescan", "settings"] = "save",
) -> AnalysisConfig:
    settings = await session.get(DetectionSettings, 1)
    if not settings:
        settings = DetectionSettings(id=1, activated=time(), generation=0, config={})
        session.add(settings)
    if action == "settings":
        # A settings form may have been open while another administrator paused the queue.
        body.paused = bool(settings.config.get("paused")) and body.enabled
    if body.enabled and not settings.config.get("enabled"):
        settings.activated = time()
    if action == "missing":
        # Include files discovered after this transaction, even on first activation.
        settings.expedite = True
    settings.config = body.model_dump()
    settings.generation += 1
    if action == "rescan":
        await session.execute(delete(Analysis))
    if action in ("retry", "missing"):
        await session.execute(
            update(Analysis).where(Analysis.state == "error").values(state="pending", error=None, priority=1)
        )
    if action == "missing":
        await session.execute(update(Analysis).where(Analysis.state == "pending").values(priority=1))
    await session.commit()
    queue.wake.set()
    return body


@router.post("/dashboard/segments/{action}")
async def control(
    action: Literal["pause", "resume", "missing", "retry", "rescan"], session: DB, admin: Admin
) -> AnalysisConfig:
    """Operate on persisted settings without posting a stale form from the jobs page."""
    settings = await session.get(DetectionSettings, 1)
    cfg = AnalysisConfig.model_validate(settings.config) if settings else AnalysisConfig()
    if action in ("pause", "resume"):
        cfg.paused = action == "pause"
        return await configure(cfg, session, admin)
    return await configure(cfg, session, admin, action)
