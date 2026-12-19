"""One extra TLS socket for the existing ASGI app. No second app lifespan."""

import asyncio
import contextlib
import logging
import ssl
from datetime import UTC, datetime
from ipaddress import IPv4Address
from typing import cast

import uvicorn
from fastapi import FastAPI
from uvicorn.protocols.http.h11_impl import H11Protocol
from uvicorn.server import ServerState

from app.services import certificates

logger = logging.getLogger(__name__)


class Handshake(asyncio.Protocol):
    """Only hand authenticated server contexts to HTTP, never an ACME context."""

    def __init__(self, owner: NativeHTTPS):
        self.owner = owner

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        tls = transport.get_extra_info("ssl_object")
        transport = cast("asyncio.Transport", transport)
        if not tls or tls.context is not self.owner.active():
            transport.close()
            return
        protocol = H11Protocol(self.owner.config, self.owner.state, {})
        transport.set_protocol(protocol)
        protocol.connection_made(transport)


class NativeHTTPS:
    def __init__(self, app: FastAPI, bind: str, port: int):
        self.bind = bind
        self.port = port
        self.config = uvicorn.Config(
            app, proxy_headers=False, lifespan="off", log_config=None, interface="asgi3", http="h11"
        )
        self.config.load()
        self.state = ServerState()
        self.server: asyncio.Server | None = None
        self.host = ""
        self.challenge_name = ""
        self.challenge: ssl.SSLContext | None = None
        self.cert: certificates.Certificate | None = None
        self.task: asyncio.Task[None] | None = None
        self.failed = False

    def active(self) -> ssl.SSLContext | None:
        if self.cert and self.cert.expires > datetime.now(UTC) and self.server:
            return self.cert.context
        return None

    def choose(self, tls: ssl.SSLObject | ssl.SSLSocket, name: str | None, _context: ssl.SSLContext) -> int | None:
        name = (name or "").lower().rstrip(".")
        if self.challenge and name == self.challenge_name:
            tls.context = self.challenge
        elif (ctx := self.active()) and (name == self.host or (not name and self.challenge_name != self.host)):
            tls.context = ctx
        else:
            return ssl.ALERT_DESCRIPTION_UNRECOGNIZED_NAME
        return None

    async def listen(self):
        # Reserve the exact port before opening NAT. No certificate means even
        # a successfully forwarded TCP connection cannot reach the application.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.options |= ssl.OP_NO_TICKET
        context.num_tickets = 0
        context.sni_callback = self.choose
        self.server = await asyncio.get_running_loop().create_server(
            lambda: Handshake(self), self.bind, self.port, ssl=context, ssl_handshake_timeout=8
        )

    async def reset(self):
        self.cert = None
        self.challenge = None
        self.failed = False
        for connection in list(self.state.connections):
            # The admin can be disabling this very listener. Let that response
            # drain with keep-alive disabled, but terminate unrelated streams.
            if (
                isinstance(connection, H11Protocol)
                and connection.scope is not None
                and connection.scope.get("ferelix.finish_response")
            ):
                connection.shutdown()
            else:
                connection.transport.abort()
        if self.task:
            self.task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.task
            self.task = None
        self.host = ""

    async def stop(self):
        if self.server:
            self.server.close()
            self.server = None
        await self.reset()

    async def configure(self, host: str):
        if host != self.host:
            await self.reset()
            self.host = host
            try:
                self.challenge_name = IPv4Address(host).reverse_pointer
            except ValueError:
                self.challenge_name = host
            self.task = asyncio.create_task(self.maintain(host))

    def publish(self, context: ssl.SSLContext | None):
        self.challenge = context

    async def maintain(self, host: str):
        try:
            self.cert = await asyncio.to_thread(certificates.cached_certificate, host)
        except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - expired or unreadable cache
            logger.warning("Cannot reuse cached HTTPS certificate (%s)", type(exc).__name__)
        delay = 300
        while True:
            if self.cert and (remaining := (self.cert.renew - datetime.now(UTC)).total_seconds()) > 0:
                await asyncio.sleep(min(remaining, 3600))
                continue
            try:
                async with asyncio.timeout(180):
                    self.cert = await certificates.issue(host, self.publish)
                self.failed = False
                delay = 300
            except Exception as exc:  # ruff: ignore[catch-exception-or-base-exception] - preserve a valid certificate on ACME failure
                self.failed = True
                logger.warning("HTTPS issuance failed (%s), retrying in %s seconds", type(exc).__name__, delay)
                await asyncio.sleep(delay)
                delay = min(3600, delay * 2)
