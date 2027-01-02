"""Use only loopback sockets. No multicast or router traffic."""

import asyncio
import json
import socket
from contextlib import suppress

import pytest
from pydantic import ValidationError

from app.services import discovery
from app.services.remote_access import RemoteAccess, RemoteConfig


def test_discovery_modes(monkeypatch):
    monkeypatch.delenv("FERELIX_MDNS_PORT", raising=False)
    assert discovery.destination(RemoteConfig()) is None
    monkeypatch.setenv("FERELIX_MDNS_PORT", "8777")
    assert discovery.destination(RemoteConfig()) == {"port": 8777}
    assert discovery.destination(RemoteConfig(discovery_enabled=False)) is None
    assert discovery.destination(RemoteConfig(enabled=True, mode="external")) is None
    domain = RemoteConfig(enabled=True, mode="domain", domain="Video.Example.ORG", accept_terms=True)
    assert discovery.destination(domain) == {"url": "https://video.example.org"}
    proxy = RemoteConfig(enabled=True, mode="proxy", domain="Video.Example.ORG", public_port=9443)
    assert discovery.destination(proxy) == {"url": "https://video.example.org:9443"}
    auto = RemoteConfig(enabled=True, mode="ip", automatic=True, accept_terms=True)
    assert discovery.destination(auto) is None
    assert discovery.destination(auto, "1.2.3.4") == {"url": "https://1.2.3.4"}


@pytest.mark.parametrize(
    "value", ["http://host", "ftp://host", "https://user:pw@host", "host?token=1", "host#hash", "host:0"]
)
def test_invalid_public_url(value):
    with pytest.raises(ValidationError):
        RemoteConfig(public_url=value)


@pytest.mark.parametrize("backend", ["asyncio", "uvloop"])
def test_udp_discovery_respects_live_config(monkeypatch, unused_udp_port, backend):
    factory = pytest.importorskip("uvloop").new_event_loop if backend == "uvloop" else None
    asyncio.run(_check_udp_discovery(monkeypatch, unused_udp_port), loop_factory=factory)


async def _check_udp_discovery(monkeypatch, unused_udp_port):
    monkeypatch.setattr(discovery, "UDP_PORT", unused_udp_port)
    service = RemoteAccess()
    config = RemoteConfig(
        enabled=True, mode="external", discovery_enabled=True, public_url="Media.example.org:8443/path/"
    )
    service.configure_discovery(config)
    task = asyncio.create_task(discovery.discoverable(service))
    nonce = "01" * 16
    query = f"FERELIX/1 {nonce}".encode()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        client.settimeout(0.2)
        endpoint = ("127.0.0.1", unused_udp_port)

        async def receive():
            data, peer = await asyncio.to_thread(client.recvfrom, 1024)
            assert peer == endpoint
            return json.loads(data)

        async def probe():
            for _ in range(10):
                client.sendto(query, endpoint)
                try:
                    return await receive()
                except TimeoutError:
                    pass
            pytest.fail("No reply from discovery service")

        try:
            assert await probe() == {"ferelix": 1, "nonce": nonce, "url": "https://media.example.org:8443/path"}
            client.sendto(b"FERELIX/1 invalid", endpoint)
            with pytest.raises(TimeoutError):
                await receive()
            service.configure_discovery(RemoteConfig(discovery_enabled=False))
            client.sendto(query, endpoint)
            with pytest.raises(TimeoutError):
                await receive()
            service.configure_discovery(config.model_copy(update={"public_url": "https://new.example.org"}))
            assert await probe() == {"ferelix": 1, "nonce": nonce, "url": "https://new.example.org"}
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


async def test_native_discovery_waits_for_setup_and_respects_local_only(monkeypatch):
    monkeypatch.setenv("FERELIX_MDNS_PORT", "8000")
    local_only = discovery.native_discovery_gate(None)
    assert not RemoteConfig().discovery_enabled
    ready = discovery.native_discovery_gate(9000)
    config = RemoteConfig()
    assert config.discovery_enabled and config.lan_port == 9000
    started = asyncio.Event()

    async def transport(*args):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(discovery, "respond", transport)
    monkeypatch.setattr(discovery, "announce", transport)
    for gate in (local_only, ready):
        service = RemoteAccess()
        service.configure_discovery(config)
        task = asyncio.create_task(discovery.discoverable(service, gate))
        try:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(started.wait(), 0.05)
            if gate is ready:
                ready.set()
                await asyncio.wait_for(started.wait(), 1)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
