"""Announce a reachable Ferelix HTTP endpoint on the local network."""

import asyncio
import logging
import os
import socket
from ipaddress import IPv4Address

import ifaddr
from zeroconf import IPVersion, ServiceInfo
from zeroconf.asyncio import AsyncZeroconf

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


async def discoverable():
    try:
        if port := os.getenv("FERELIX_MDNS_PORT"):
            await announce(int(port), os.getenv("FERELIX_MDNS_ADDRESS"))
    except Exception:
        logging.getLogger(__name__).exception("LAN announcement failed")


if __name__ == "__main__":
    # Run on the Docker host with the published port when using bridge networking.
    asyncio.run(announce(int(os.environ["FERELIX_MDNS_PORT"]), os.getenv("FERELIX_MDNS_ADDRESS")))
