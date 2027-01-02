"""LAN discovery via UDP requests and legacy HTTP DNS-SD."""

import asyncio
import json
import logging
import os
import re
import socket
import time
from ipaddress import IPv4Address
from typing import TYPE_CHECKING, cast

import ifaddr
from zeroconf import IPVersion, ServiceInfo
from zeroconf.asyncio import AsyncZeroconf

if TYPE_CHECKING:
    from app.services.remote_access import RemoteAccess, RemoteConfig

UDP_PORT = 45821
QUERY = re.compile(rb"FERELIX/1 ([0-9a-f]{32})")
SERVICE = "_ferelix._tcp.local."


async def announce(port: int, address: str | None = None):
    addresses = (
        [address]
        if address
        else [
            ip.ip
            for adapter in ifaddr.get_adapters()
            for ip in adapter.ips
            if isinstance(ip.ip, str) and not IPv4Address(ip.ip).is_loopback and IPv4Address(ip.ip).is_private
        ]
    )
    if not addresses:
        return
    host = socket.gethostname().split(".")[0]
    info = ServiceInfo(
        SERVICE, f"Ferelix ({host}).{SERVICE}", port=port, parsed_addresses=addresses, server=f"{host}.local."
    )
    zc = AsyncZeroconf(interfaces=addresses, ip_version=IPVersion.V4Only)
    try:
        await zc.async_register_service(info, allow_name_change=True)
        await asyncio.Event().wait()
    finally:
        await zc.async_close()


def destination(config: RemoteConfig, hostname: str = "") -> dict[str, str | int] | None:
    if not config.discovery_enabled:
        return None
    if not config.enabled:
        # Docker rewrites the source address. The client must use the packet sender.
        return {"port": config.lan_port}
    if config.mode == "external":
        return {"url": config.public_url} if config.public_url else None
    host = (hostname if config.automatic else config.public_ip) if config.mode == "ip" else config.domain
    if not host:
        return None
    port = "" if config.public_port == 443 else f":{config.public_port}"
    return {"url": f"https://{host.lower()}{port}"}


class _DiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self, service: RemoteAccess, config: RemoteConfig):
        self.service = service
        self.config = config
        self.window = time.monotonic()
        self.remaining = 20
        self.closed = asyncio.get_running_loop().create_future()

    def connection_made(self, transport: asyncio.BaseTransport) -> None:
        self.transport = cast("asyncio.DatagramTransport", transport)

    def connection_lost(self, exc: Exception | None) -> None:
        if not self.closed.done():
            if exc:
                self.closed.set_exception(exc)
            else:
                self.closed.set_result(None)

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        match = QUERY.fullmatch(data)
        if not match or not IPv4Address(addr[0]).is_private or addr[1] < 1024:
            return
        now = time.monotonic()
        if now - self.window >= 1:
            self.window, self.remaining = now, 20
        if not self.remaining or self.service.discovery_changed.is_set():
            return
        target = destination(self.config, self.service.snapshot().hostname)
        if target:
            self.remaining -= 1
            reply = json.dumps({"ferelix": 1, "nonce": match[1].decode(), **target}).encode()
            self.transport.sendto(reply, addr)


async def respond(service: RemoteAccess, config: RemoteConfig):
    # uvloop supports datagram transports but not loop.sock_recvfrom.
    transport, protocol = await asyncio.get_running_loop().create_datagram_endpoint(
        lambda: _DiscoveryProtocol(service, config), local_addr=("0.0.0.0", UDP_PORT)
    )
    try:
        await protocol.closed
    finally:
        transport.close()


def native_discovery_gate(port: int | None) -> asyncio.Event:
    """Set defaults before lifespan starts. Local-only launchers never open the gate."""
    if port is None:
        os.environ.pop("FERELIX_MDNS_PORT", None)
    else:
        os.environ["FERELIX_MDNS_PORT"] = str(port)
    return asyncio.Event()


async def discoverable(service: RemoteAccess, ready: asyncio.Event | None = None):
    if ready is not None:
        await ready.wait()
    while True:
        service.discovery_changed.clear()
        config = service.discovery_config
        tasks = [asyncio.create_task(service.discovery_changed.wait())]
        if config and config.discovery_enabled:
            tasks.append(asyncio.create_task(respond(service, config)))
            # Legacy DNS-SD clients interpret every advertisement as plain HTTP.
            if not config.enabled:
                tasks.append(asyncio.create_task(announce(config.lan_port, os.getenv("FERELIX_MDNS_ADDRESS"))))
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if error := task.exception():
                    logging.getLogger(__name__).error("LAN announcement failed", exc_info=error)
            if not service.discovery_changed.is_set():
                # Keep the other transport available while waiting to retry.
                await asyncio.wait([tasks[0]], timeout=30)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    # Run on the Docker host with the published port when using bridge networking.
    asyncio.run(announce(int(os.environ["FERELIX_MDNS_PORT"]), os.getenv("FERELIX_MDNS_ADDRESS")))
