"""Admin settings and a stateless per-process HTTPS challenge."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.dependencies import require_admin
from app.services.gateway import preview_address
from app.services.remote_access import (
    RemoteAccess,
    RemoteConfig,
    RemoteSettings,
    RemoteStatus,
    active_admin,
    proof,
    read_config,
)
from app.services.settings import get_or_create_settings

router = APIRouter(prefix="/api/v1/remote", tags=["remote"])
admin = [Depends(require_admin)]
Session = Annotated[AsyncSession, Depends(get_session)]


@router.get("/probe/{nonce}", response_class=PlainTextResponse)
def probe(nonce: str):
    return PlainTextResponse(proof(nonce), headers={"Cache-Control": "no-store"})


def controller(request: Request) -> RemoteAccess:
    return request.app.state.remote


@router.get("", dependencies=admin)
async def get_remote(request: Request, session: Session) -> RemoteSettings:
    return RemoteSettings(config=await read_config(session), status=controller(request).snapshot())


@router.put("", dependencies=admin)
async def set_remote(config: RemoteConfig, request: Request, session: Session) -> RemoteSettings:
    service = controller(request)
    async with service.lock:
        request.scope["ferelix.finish_response"] = True
        settings = await get_or_create_settings(session)
        previous = service.discovery_config
        settings.remote_access = config.model_dump()
        await session.commit()
        service.configure_discovery(config)
        local_fields = {"public_url", "discovery_enabled", "lan_port"}
        if previous is not None and previous.model_dump(exclude=local_fields) == config.model_dump(
            exclude=local_fields
        ):
            return RemoteSettings(config=config, status=service.snapshot())
        await service.release()
        service.status = RemoteStatus(
            state="disabled" if not config.enabled else "externalProxy" if config.mode == "external" else "checking",
            cleanup_failed=service.status.cleanup_failed,
        )
        service.wake.set()
        return RemoteSettings(config=config, status=service.snapshot())


@router.post("/preview", dependencies=admin)
def preview_remote_address() -> str | None:
    return preview_address()


@router.post("/test", dependencies=admin)
async def test_remote(request: Request, session: Session) -> RemoteSettings:
    service = controller(request)
    async with service.lock:
        request.scope["ferelix.finish_response"] = True
        config = await read_config(session)
        admin_exists = await active_admin(session)
        await session.rollback()
        await service.reconcile(config, admin_exists)
        return RemoteSettings(config=config, status=service.snapshot())
