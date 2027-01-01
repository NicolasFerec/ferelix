"""One-use TV authorizations. Pending codes live only in the single API worker."""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from time import monotonic
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import get_current_active_user
from app.models import RefreshToken, User
from app.services.devices import Installation, TokenResponse, issue_tokens, revoke_device

generic = APIRouter(prefix="/api/v1/auth/pairing", tags=["Pairing"])
router = APIRouter(prefix="/api/v1/auth/tv", tags=["TV"])
DB = Annotated[AsyncSession, Depends(get_session)]
Viewer = Annotated[User, Depends(get_current_active_user)]
TTL = 300


@dataclass
class Pending:
    name: str
    installation: Installation
    secret: str
    expires: float
    owner: tuple[int, int] | None = None
    next_poll: float = 0


pending: dict[str, Pending] = {}
limits: dict[tuple[str, str], tuple[float, int]] = {}


def check(request: Request, action: str):
    now = monotonic()
    for code in list(pending):
        if pending[code].expires <= now:
            del pending[code]
    for key in list(limits):
        if limits[key][0] <= now:
            del limits[key]
    key = (request.client.host if request.client else "", action)
    until, count = limits.get(key, (now + 60, 0))
    if count >= 30 or len(limits) > 4096:
        raise HTTPException(429, "Too many requests")
    limits[key] = (until, count + 1)


class Device(Installation):
    device_type: Literal["web", "android_tv", "android", "tizen"] = "android_tv"
    name: str = Field(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f]+$")


class PairCode(BaseModel):
    code: str = Field(pattern="^[A-Z2-9]{8}$")


class Poll(PairCode):
    secret: str = Field(pattern="^[A-Za-z0-9_-]{43}$")


@generic.post("/start")
@router.post("/start")
async def start(request: Request, device: Device) -> dict[str, str]:
    check(request, "start")
    if len(pending) >= 512:
        raise HTTPException(429)
    while True:
        code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        if code not in pending:
            break
    entry = Pending(device.name, device, secrets.token_urlsafe(32), monotonic() + TTL)
    pending[code] = entry
    return {"code": code, "secret": entry.secret}


@generic.post("/preview")
@router.post("/preview", response_model_exclude_unset=True)
async def preview(request: Request, data: PairCode, user: Viewer) -> Device:
    check(request, "preview")
    entry = pending.get(data.code)
    if entry is None or entry.owner:
        raise HTTPException(404)
    return (
        Device(name=entry.name, device_type=entry.installation.device_type)
        if "/pairing/" in request.url.path
        else Device(name=entry.name)
    )


@generic.post("/approve", status_code=204)
@router.post("/approve", status_code=204)
async def approve(request: Request, data: PairCode, user: Viewer) -> None:
    check(request, "approve")
    entry = pending.get(data.code)
    if entry is None or entry.owner:
        raise HTTPException(404)
    entry.owner = (user.id, user.credentials_version)


@generic.post("/cancel", status_code=204)
async def cancel_pairing(data: Poll) -> None:
    """Only the initiating device can retire an unused or unclaimed ticket."""
    entry = pending.get(data.code)
    if entry and secrets.compare_digest(entry.secret, data.secret):
        del pending[data.code]


@generic.post("/poll")
@router.post("/poll")
async def poll(data: Poll, session: DB) -> TokenResponse | None:
    entry = pending.get(data.code)
    now = monotonic()
    if not entry or now >= entry.expires or not secrets.compare_digest(entry.secret, data.secret):
        raise HTTPException(410)
    if entry.next_poll > now:
        raise HTTPException(429)
    entry.next_poll = now + 1
    if not entry.owner:
        return None
    del pending[data.code]
    uid, version = entry.owner
    user = await session.get(User, uid)
    if not user or not user.is_active or user.credentials_version != version:
        raise HTTPException(410)
    return await issue_tokens(user, session, entry.name, entry.installation, paired=True)


class PairedDevice(BaseModel):
    name: str
    id: str


@router.get("/devices")
async def devices(user: Viewer, session: DB) -> list[PairedDevice]:
    rows = await session.scalars(
        select(RefreshToken.device_info).where(
            RefreshToken.user_id == user.id,
            RefreshToken.expires_at > datetime.now(UTC),
            RefreshToken.device_info.startswith("tv:"),
        )
    )
    return [PairedDevice(id=row[3:35], name=row[36:]) for row in rows if row and len(row) > 36]


@router.delete("/devices/{device_id}", status_code=204)
async def revoke(device_id: str, user: Viewer, session: DB) -> None:
    if len(device_id) != 32 or not device_id.isalnum():
        raise HTTPException(404)
    sid = await session.scalar(
        select(RefreshToken.device_session_id).where(
            RefreshToken.user_id == user.id, RefreshToken.device_info.startswith(f"tv:{device_id}:")
        )
    )
    if sid:
        await revoke_device(session, user.id, sid)
