"""One worker per server. Never infer Internet reachability from a LAN probe."""

import asyncio
import contextlib
import hashlib
import hmac
import http.client
import logging
import os
import secrets
import socket
import ssl
from datetime import datetime
from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker
from app.models import Settings, User
from app.services.gateway import IGD, PCP, Problem, Target, network, public_ip, select_gateway
from app.services.native_https import NativeHTTPS

logger = logging.getLogger(__name__)
_secret = secrets.token_bytes(32)


def legacy_lan_port() -> int | None:
    try:
        port = int(os.getenv("FERELIX_MDNS_PORT") or 0)
    except ValueError:
        return None
    return port if 0 < port <= 65535 else None


class RemoteConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Existing rows lack mode and describe the dedicated proxy mapping from v1.
    mode: Literal["proxy", "external", "ip", "domain"] = "proxy"
    public_url: str = Field(default="", max_length=512)
    discovery_enabled: bool = Field(default_factory=lambda: legacy_lan_port() is not None)
    lan_port: int = Field(default_factory=lambda: legacy_lan_port() or 8659, ge=1, le=65535)
    tls_port: int = Field(default=8443, ge=1, le=65535)
    public_ip: str = Field(default="", max_length=15)
    accept_terms: bool = False
    enabled: bool = False
    automatic: bool = False
    domain: str = Field(
        default="", max_length=253, pattern=r"^$|^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}$"
    )
    proxy_port: int = Field(default=443, ge=1, le=65535)
    public_port: int = Field(default=443, ge=1, le=65535)

    @field_validator("public_url")
    @classmethod
    def validate_public_url(cls, value: str) -> str:
        value = value.strip()
        if not value:
            return ""
        if any(c.isspace() or c in "\\?#@" for c in value) or value.lower().startswith("http:"):
            raise ValueError("Expected a public HTTPS address")
        url = HttpUrl(value if "://" in value else "https://" + value)
        normalized = str(url).rstrip("/")
        if url.scheme != "https" or not url.port or len(normalized) > 512:
            raise ValueError("Expected a public HTTPS address")
        return normalized

    @model_validator(mode="after")
    def validate_mode(self):
        if not self.enabled:
            return self
        if self.mode == "external":
            if self.automatic:
                raise ValueError("An external proxy manages its own forwarding")
            return self
        if self.mode in ("ip", "domain"):
            if not self.accept_terms or self.public_port != 443:
                raise ValueError("Automatic HTTPS requires terms acceptance and public TCP 443")
            if self.mode == "ip" and not self.automatic and not public_ip(self.public_ip):
                raise ValueError("Public IPv4 address required")
        if self.mode in ("domain", "proxy") and not self.domain:
            raise ValueError("HTTPS domain required")
        return self


class RemoteStatus(BaseModel):
    hostname: str = ""
    expires: datetime | None = None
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
    def __init__(self, app: FastAPI | None = None):
        self.app = app
        self.listener: NativeHTTPS | None = None
        self.lease: IGD | PCP | None = None
        self.status = RemoteStatus()
        self.lock = asyncio.Lock()
        self.wake = asyncio.Event()
        self.stopping = False
        self.discovery_changed = asyncio.Event()
        self.discovery_config: RemoteConfig | None = None

    def configure_discovery(self, config: RemoteConfig):
        if config != self.discovery_config:
            self.discovery_config = config
            self.discovery_changed.set()

    def snapshot(self) -> RemoteStatus:
        status = self.status.model_copy()
        if self.listener and self.listener.host and status.state == "issuing":
            status.hostname = self.listener.host
            if self.listener.active() and self.listener.cert:
                status.expires = self.listener.cert.expires
                status.state = "renewalFailed" if self.listener.failed else "ready"
            elif self.listener.failed:
                status.state = "acmeFailed"
        return status

    async def release(self):
        if self.listener:
            await self.listener.stop()
            self.listener = None
        if not self.lease:
            return
        lease, self.lease = self.lease, None
        try:
            await asyncio.to_thread(lease.remove)
        except Exception:  # ruff: ignore[catch-exception-or-base-exception] - isolate gateway failures from local playback
            self.status.cleanup_failed = True
            logger.warning("Cannot confirm remote lease removal. Check the router.")

    async def prepare_listener(self, bind: str, port: int):
        if self.listener and (self.listener.bind, self.listener.port) != (bind, port):
            await self.release()
        if not self.listener:
            if self.app is None:
                raise Problem("error")
            self.listener = NativeHTTPS(self.app, bind, port)
            try:
                await self.listener.listen()
            except OSError as exc:
                raise Problem("bind") from exc

    async def forward(self, target: Target):
        if not self.lease:
            self.lease = await asyncio.to_thread(select_gateway, target)
        self.status.protocol = "UPnP" if isinstance(self.lease, IGD) else "PCP"
        await asyncio.to_thread(self.lease.renew)
        self.status.external = self.lease.address
        if not public_ip(self.lease.address):
            raise Problem("nat")

    async def setup(self, config: RemoteConfig):
        native = config.mode in ("domain", "ip")
        # Manual native forwarding also works in a bridged container.
        if config.automatic or not native:
            self.status.local, self.status.gateway = await asyncio.to_thread(network)
        port = config.tls_port if native else config.proxy_port
        target = Target(self.status.local, self.status.gateway, port, config.public_port)
        if (self.lease and (self.lease.target != target or not config.automatic)) or (self.listener and not native):
            await self.release()
        if native:
            await self.prepare_listener(target.local or "0.0.0.0", port)
        else:
            await asyncio.to_thread(verify_proxy, config, target.local)
        if config.automatic:
            await self.forward(target)
        if native and self.listener:
            host = config.domain.lower() if config.mode == "domain" else self.status.external or config.public_ip
            self.status.state = "issuing"
            await self.listener.configure(host)
        else:
            self.status.state = "mapped" if config.automatic else "manual"

    async def reconcile(self, config: RemoteConfig, admin: bool):
        self.status = RemoteStatus(state="checking", cleanup_failed=self.status.cleanup_failed)
        try:
            if not config.enabled or config.mode == "external" or not admin:
                await self.release()
                self.status.state = (
                    "disabled" if not config.enabled else "externalProxy" if config.mode == "external" else "admin"
                )
                return
            await self.setup(config)
        except Problem as exc:
            self.status.state = str(exc)
            if self.lease:
                self.status.external = self.lease.address
            if str(exc) == "conflict":
                self.lease = None
            await self.release()
        except Exception:  # ruff: ignore[catch-exception-or-base-exception] - isolate gateway errors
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
                            admin = config.enabled and config.mode != "external" and await active_admin(session)
                        self.configure_discovery(config)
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
