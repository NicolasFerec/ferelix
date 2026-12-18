"""One worker per server. Never infer Internet reachability from a LAN probe."""

import asyncio
import contextlib
import hashlib
import hmac
import http.client
import logging
import secrets
import socket
import ssl
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker
from app.models import Settings, User
from app.services.gateway import IGD, PCP, Problem, Target, network, public_ip, select_gateway

logger = logging.getLogger(__name__)
_secret = secrets.token_bytes(32)


class RemoteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = False
    automatic: bool = False
    domain: str = Field(
        default="", max_length=253, pattern=r"^$|^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$"
    )
    proxy_port: int = Field(default=443, ge=1, le=65535)
    public_port: int = Field(default=443, ge=1, le=65535)

    @model_validator(mode="after")
    def require_domain(self):
        if self.enabled and not self.domain:
            raise ValueError("HTTPS domain required")
        return self


class RemoteStatus(BaseModel):
    state: str = "disabled"
    local: str = ""
    gateway: str = ""
    external: str = ""
    protocol: Literal["UPnP", "PCP", ""] = ""
    cleanup_failed: bool = False


class RemoteSettings(BaseModel):
    config: RemoteConfig
    status: RemoteStatus


def proof(nonce: str) -> str:
    return hmac.new(_secret, nonce.encode(), hashlib.sha256).hexdigest()


def verify_proxy(config: RemoteConfig, local: str):
    # Connect to the actual NAT target, using the configured DNS name only for TLS and Host.
    nonce = secrets.token_hex(16)
    host = config.domain if config.public_port == 443 else f"{config.domain}:{config.public_port}"
    conn = http.client.HTTPConnection(local, config.proxy_port, timeout=4)
    try:
        with socket.create_connection((local, config.proxy_port), timeout=4) as raw:
            conn.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=config.domain)
            conn.request("GET", f"/api/v1/remote/probe/{nonce}", headers={"Host": host, "Cache-Control": "no-store"})
            response = conn.getresponse()
            if response.status != 200 or response.read(65) != proof(nonce).encode():
                raise Problem("proxy")
    except (OSError, http.client.HTTPException) as exc:
        raise Problem("proxy") from exc
    finally:
        conn.close()

    # Some proxies multiplex HTTP and HTTPS on the same socket. A TLS-only
    # listener can close this connection or return a protocol error (e.g. 400).
    plain = http.client.HTTPConnection(local, config.proxy_port, timeout=4)
    try:
        plain.request("GET", f"/api/v1/remote/probe/{nonce}", headers={"Host": host})
        if plain.getresponse().status < 400:
            raise Problem("proxy")
    except ConnectionResetError, BrokenPipeError, http.client.RemoteDisconnected:
        pass
    except (OSError, http.client.HTTPException) as exc:
        raise Problem("proxy") from exc
    finally:
        plain.close()


async def read_config(session: AsyncSession) -> RemoteConfig:
    data = await session.scalar(select(Settings.remote_access).where(Settings.id == 1))
    return RemoteConfig.model_validate(data or {})


async def active_admin(session: AsyncSession) -> bool:
    return bool(
        await session.scalar(select(User.id).where(User.is_admin, User.is_active, User.password.is_not(None)).limit(1))
    )


class RemoteAccess:
    def __init__(self):
        self.lease: IGD | PCP | None = None
        self.status = RemoteStatus()
        self.lock = asyncio.Lock()
        self.wake = asyncio.Event()
        self.stopping = False

    async def release(self):
        if not self.lease:
            return
        lease, self.lease = self.lease, None
        try:
            await asyncio.to_thread(lease.remove)
        except Exception:  # ruff: ignore[catch-exception-or-base-exception] - isolate gateway failures from local playback
            self.status.cleanup_failed = True
            logger.warning("Cannot confirm remote lease removal. Check the router.")

    async def reconcile(self, config: RemoteConfig, admin: bool):
        self.status = RemoteStatus(state="checking", cleanup_failed=self.status.cleanup_failed)
        try:
            if not config.enabled or not admin:
                await self.release()
                self.status.state = "disabled" if not config.enabled else "admin"
                return
            local, gateway = await asyncio.to_thread(network)
            target = Target(local, gateway, config.proxy_port, config.public_port)
            self.status.local = local
            self.status.gateway = gateway
            if self.lease and (self.lease.target != target or not config.automatic):
                await self.release()
            await asyncio.to_thread(verify_proxy, config, local)
            if not config.automatic:
                self.status.state = "manual"
                return
            if not self.lease:
                self.lease = await asyncio.to_thread(select_gateway, target)
            self.status.protocol = "UPnP" if isinstance(self.lease, IGD) else "PCP"
            await asyncio.to_thread(self.lease.renew)
            self.status.external = self.lease.address
            if not public_ip(self.lease.address):
                raise Problem("nat")
            self.status.state = "mapped"
        except Problem as exc:
            self.status.state = str(exc)
            if self.lease:
                self.status.external = self.lease.address
            if str(exc) == "conflict":
                self.lease = None
            await self.release()
        except Exception:  # ruff: ignore[catch-exception-or-base-exception] - isolate gateway failures from local playback
            self.status.state = "gateway"
            await self.release()

    async def run(self):
        try:
            while not self.stopping:
                self.wake.clear()
                async with self.lock:
                    try:
                        async with async_session_maker() as session:
                            config = await read_config(session)
                            admin = config.enabled and await active_admin(session)
                        await self.reconcile(config, admin)
                    except Exception:  # ruff: ignore[catch-exception-or-base-exception] - isolate gateway failures from local playback
                        self.status.state = "error"
                        await self.release()
                delay = min(60, self.lease.lifetime / 2) if self.lease else 60
                if not self.stopping:
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self.wake.wait(), delay)
        finally:
            await self.release()
