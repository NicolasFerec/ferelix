"""Loopback TLS handshakes with an offline CA and simulated authorization."""

import asyncio
import hashlib
import socket
import ssl
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from acme import messages
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from josepy.jwk import JWKEC

from app.services import certificates as certs
from app.services import remote_access as remote
from app.services.native_https import NativeHTTPS


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("FERELIX_TLS_DIR", str(tmp_path / "tls"))
    monkeypatch.setattr(certs, "account", Mock(side_effect=AssertionError("ACME network disabled")))
    monkeypatch.setattr(remote, "network", Mock(side_effect=AssertionError("real router disabled")))


def authority():
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test root")])
    now = datetime.now(UTC)
    base = (
        x509
        .CertificateBuilder()
        .issuer_name(name)
        .not_valid_before(now - timedelta(minutes=2))
        .not_valid_after(now + timedelta(days=6))
    )
    root = (
        base
        .subject_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
        .sign(key, hashes.SHA256())
    )

    def sign(csr):
        san = csr.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        leaf = (
            base
            .serial_number(2)
            .subject_name(csr.subject)
            .public_key(csr.public_key())
            .add_extension(san.value, critical=True)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256())
        )
        return leaf.public_bytes(certs.PEM).decode()

    return root.public_bytes(certs.PEM).decode(), sign


def inspect_challenge(port, name, response):
    assert response.json_dumps() == "{}" and response
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    ctx.set_alpn_protocols(["acme-tls/1"])
    with (
        socket.create_connection(("127.0.0.1", port), timeout=3) as raw,
        ctx.wrap_socket(raw, server_hostname=name) as sock,
    ):
        assert sock.selected_alpn_protocol() == "acme-tls/1"
        der = sock.getpeercert(binary_form=True)
        assert der
        proof = x509.load_der_x509_certificate(der).extensions.get_extension_for_oid(certs.ACME_IDENTIFIER)
        assert proof.critical and isinstance(proof.value, x509.UnrecognizedExtension)
        assert proof.value.value == b"\x04\x20" + hashlib.sha256(response.key_authorization.encode()).digest()
        assert not sock.recv(1)


@pytest.mark.parametrize(
    ("host", "sni", "profile"),
    [("video.example.org", "video.example.org", None), ("1.2.3.4", "4.3.2.1.in-addr.arpa", "shortlived")],
)
async def test_issue_serve_and_reload(monkeypatch, host, sni, profile):
    root, sign = authority()
    default_context = ssl.create_default_context
    monkeypatch.setattr(ssl, "create_default_context", lambda: default_context(cadata=root))
    app = FastAPI()

    @app.get("/check")
    async def check():
        return {"ok": True}

    listener = NativeHTTPS(app, "127.0.0.1", 0)
    await listener.listen()
    assert listener.server
    port = listener.server.sockets[0].getsockname()[1]
    listener.host = host
    listener.challenge_name = sni
    api = Mock()
    api.net.key = JWKEC(key=ec.generate_private_key(ec.SECP256R1()))
    challenge = messages.ChallengeBody.from_json({
        "url": "https://ca.invalid/challenge",
        "token": "a" * 32,
        "type": "tls-alpn-01",
    })
    body = SimpleNamespace(
        status=messages.STATUS_PENDING, identifier=SimpleNamespace(value=host), challenges=[challenge]
    )
    api.new_order.return_value = SimpleNamespace(authorizations=[SimpleNamespace(body=body)])
    api.answer_challenge.side_effect = lambda _, response: inspect_challenge(port, sni, response)
    api.finalize_order.side_effect = lambda *_: SimpleNamespace(
        fullchain_pem=sign(x509.load_pem_x509_csr(api.new_order.call_args.args[0]))
    )
    monkeypatch.setattr(certs, "account", lambda _: api)
    try:
        listener.cert = await asyncio.wait_for(certs.issue(host, listener.publish), timeout=8)
        assert listener.challenge is None and listener.cert.renew < listener.cert.expires
        assert api.new_order.call_args.kwargs["profile"] == profile
        api.answer_challenge.assert_called_once()
        loaded = certs.cached_certificate(host)
        assert loaded and loaded.expires == listener.cert.expires
        reader, writer = await asyncio.open_connection(
            "127.0.0.1", port, ssl=ssl.create_default_context(), server_hostname=host
        )
        writer.write(b"GET /check HTTP/1.1\r\nHost: test\r\nConnection: close\r\n\r\n")
        await writer.drain()
        assert b'{"ok":true}' in await asyncio.wait_for(reader.read(), 3)
        writer.close()
        await writer.wait_closed()
    finally:
        await listener.stop()


async def test_external_does_nothing(monkeypatch):
    proxy = Mock(side_effect=AssertionError)
    monkeypatch.setattr(remote, "verify_proxy", proxy)
    service = remote.RemoteAccess(FastAPI())
    await service.reconcile(remote.RemoteConfig(enabled=True, mode="external"), True)
    assert service.snapshot().state == "externalProxy" and service.listener is None
    proxy.assert_not_called()


@pytest.mark.parametrize(
    "data",
    [
        {"mode": "external", "automatic": True},
        {"mode": "ip", "automatic": True, "accept_terms": False},
        {"mode": "ip", "public_ip": "192.168.0.1"},
        {"mode": "ip", "public_ip": "100.64.1.1"},
        {"mode": "domain", "domain": "https://video.example.org"},
        {"mode": "domain", "domain": "example.org", "public_port": 8443},
    ],
)
def test_invalid_config(data):
    with pytest.raises(ValueError):
        remote.RemoteConfig.model_validate({"enabled": True, "accept_terms": True, **data})


async def test_bind_before_mapping_and_address_change(monkeypatch):
    service = remote.RemoteAccess(FastAPI())
    config = remote.RemoteConfig(enabled=True, mode="ip", automatic=True, accept_terms=True)
    monkeypatch.setattr(remote, "network", lambda: ("127.0.0.1", "127.0.0.2"))
    lease = Mock(address="1.2.3.4")
    select = Mock(return_value=lease)
    monkeypatch.setattr(remote, "select_gateway", select)
    listen = AsyncMock(side_effect=OSError())
    monkeypatch.setattr(NativeHTTPS, "listen", listen)
    monkeypatch.setattr(NativeHTTPS, "maintain", AsyncMock())
    await service.reconcile(config, False)
    listen.assert_not_called()
    await service.reconcile(config, True)
    select.assert_not_called()
    assert service.status.state == "bind"
    listen.side_effect = None
    await service.reconcile(config, True)
    lease.target = select.call_args.args[0]
    assert select.call_args.args[0].port == 8443 and service.snapshot().hostname == "1.2.3.4"
    lease.address = "1.2.3.5"
    await service.reconcile(config, True)
    assert service.snapshot().hostname == "1.2.3.5"
    await service.reconcile(remote.RemoteConfig(mode="external", enabled=True), True)
    assert not service.listener
    lease.remove.assert_called_once()


async def test_renewal_failure_preserves_working_certificate(monkeypatch):
    now = datetime.now(UTC)
    old = certs.Certificate(
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER), now - timedelta(seconds=1), now + timedelta(hours=1)
    )
    monkeypatch.setattr(certs, "cached_certificate", lambda _: old)
    monkeypatch.setattr(certs, "issue", AsyncMock(side_effect=OSError()))
    listener = NativeHTTPS(FastAPI(), "127.0.0.1", 0)
    await listener.listen()
    try:
        await listener.configure("example.org")
        async with asyncio.timeout(3):
            while not listener.failed:
                await asyncio.sleep(0.01)
        assert listener.active() is old.context
    finally:
        await listener.stop()


def test_uvloop_https(monkeypatch, tmp_path):
    """Linux production uses uvloop transports, which are not weak-referenceable."""
    uvloop = pytest.importorskip("uvloop")
    uvloop.run(test_issue_serve_and_reload(monkeypatch, "1.2.3.4", "4.3.2.1.in-addr.arpa", "shortlived"))


async def test_manual_without_router_and_expired_identity(monkeypatch):
    service = remote.RemoteAccess(FastAPI())
    config = remote.RemoteConfig(enabled=True, mode="domain", domain="Video.Example.org", accept_terms=True)
    monkeypatch.setattr(NativeHTTPS, "listen", AsyncMock())
    monkeypatch.setattr(NativeHTTPS, "maintain", AsyncMock())
    await service.reconcile(config, True)
    assert service.listener and service.listener.bind == "0.0.0.0"
    assert service.snapshot().hostname == "video.example.org"
    now = datetime.now(UTC)
    service.listener.cert = certs.Certificate(ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER), now - timedelta(days=1), now)
    assert not service.listener.active()
    await service.reconcile(config, False)
    assert service.listener is None and service.status.state == "admin"


async def test_challenge_withdrawn_when_validation_fails(monkeypatch):
    order = Mock()
    order.validate.side_effect = TimeoutError
    monkeypatch.setattr(certs, "start_order", lambda *_: order)
    events = []
    with pytest.raises(TimeoutError):
        await certs.issue("video.example.org", events.append)
    assert events == [order.context, None]
    order.api.finalize_order.assert_not_called()


def test_legacy_config_preserved():
    config = remote.RemoteConfig.model_validate({"enabled": True, "domain": "proxy.example.org", "automatic": True})
    assert config.mode == "proxy" and not config.accept_terms


async def test_save_over_native_https_receives_response_before_shutdown(monkeypatch, tmp_path):
    from app.routers.v1 import remote as routes

    app = FastAPI()
    app.include_router(routes.router)
    app.dependency_overrides[routes.require_admin] = lambda: True
    session = AsyncMock()
    app.dependency_overrides[routes.get_session] = lambda: session
    monkeypatch.setattr(routes, "get_or_create_settings", AsyncMock(return_value=SimpleNamespace()))
    service = remote.RemoteAccess(app)
    app.state.remote = service
    listener = NativeHTTPS(app, "127.0.0.1", 0)
    service.listener = listener
    root, sign = authority()
    key = ec.generate_private_key(ec.SECP256R1())
    host = "media.example.org"
    csr = (
        x509
        .CertificateSigningRequestBuilder()
        .subject_name(x509.Name([]))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=True)
        .sign(key, hashes.SHA256())
    )
    ctx = certs.context_from_pem(tmp_path, sign(csr).encode() + certs.private_bytes(key), "http/1.1")
    now = datetime.now(UTC)
    listener.cert = certs.Certificate(ctx, now + timedelta(days=1), now + timedelta(days=2))
    listener.host = host
    await listener.listen()
    assert listener.server
    port = listener.server.sockets[0].getsockname()[1]
    idle_reader, idle_writer = await asyncio.open_connection(
        "127.0.0.1", port, ssl=ssl.create_default_context(cadata=root), server_hostname=host
    )
    reader, writer = await asyncio.open_connection(
        "127.0.0.1", port, ssl=ssl.create_default_context(cadata=root), server_hostname=host
    )
    try:
        writer.write(
            b"PUT /api/v1/remote HTTP/1.1\r\nHost: media.example.org\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}"
        )
        await writer.drain()
        data = await asyncio.wait_for(reader.read(), 3)
        session.commit.assert_awaited_once()
        assert b"200 OK" in data and b'"state":"disabled"' in data
        assert service.listener is None
        assert await asyncio.wait_for(idle_reader.read(), 3) == b""
    finally:
        idle_writer.close()
        writer.close()
        await service.release()
