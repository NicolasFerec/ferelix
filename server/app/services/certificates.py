"""Let's Encrypt orders for a single IPv4 address or DNS name (RFCs 8737 and 8738)."""

import asyncio
import hashlib
import os
import ssl
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from ipaddress import IPv4Address
from pathlib import Path
from typing import cast

from acme import challenges, client, errors, messages
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.verification import PolicyBuilder, Store
from josepy.b64 import b64encode
from josepy.jwa import ES256
from josepy.jwk import JWKEC

DIRECTORY = "https://acme-v02.api.letsencrypt.org/directory"
ACME_IDENTIFIER = x509.ObjectIdentifier("1.3.6.1.5.5.7.1.31")
PEM = serialization.Encoding.PEM


class AlpnResponse(challenges.KeyAuthorizationChallengeResponse):
    # The ACME library preserves unknown challenge types. Use its standard
    # key authorization response so the JWS payload is {} and not POST-as-GET.
    typ = "tls-alpn-01"


@dataclass(frozen=True)
class Certificate:
    context: ssl.SSLContext
    renew: datetime
    expires: datetime


def identifier(host: str) -> x509.IPAddress | x509.DNSName:
    try:
        return x509.IPAddress(IPv4Address(host))
    except ValueError:
        return x509.DNSName(host)


def private_bytes(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def private_directory() -> Path:
    directory = Path(os.getenv("FERELIX_TLS_DIR", "~/.local/share/ferelix/tls")).expanduser()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or (os.name == "posix" and directory.stat().st_mode & 0o077):
        raise PermissionError("TLS directory must be private")
    return directory


def atomic_write(path: Path, data: bytes) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            stream.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def context_from_pem(directory: Path, bundle: bytes, protocol: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_alpn_protocols([protocol])
    with tempfile.NamedTemporaryFile(dir=directory, delete_on_close=False) as stream:
        stream.write(bundle)
        stream.close()
        ctx.load_cert_chain(stream.name)
    return ctx


def certificate(directory: Path, host: str, bundle: bytes) -> Certificate:
    chain = x509.load_pem_x509_certificates(bundle)
    roots = ssl.create_default_context().get_ca_certs(binary_form=True)
    store = Store([x509.load_der_x509_certificate(root) for root in roots])
    verifier = PolicyBuilder().store(store).build_server_verifier(identifier(host))
    verifier.verify(chain[0], chain[1:])
    ctx = context_from_pem(directory, bundle, "http/1.1")
    start, end = chain[0].not_valid_before_utc, chain[0].not_valid_after_utc
    return Certificate(ctx, start + (end - start) * 2 / 3, end)


def bundle_path(directory: Path, host: str) -> Path:
    return directory / (hashlib.sha256(host.encode()).hexdigest() + ".pem")


def cached_certificate(host: str) -> Certificate | None:
    directory = private_directory()
    path = bundle_path(directory, host)
    if not path.exists():
        return None
    return certificate(directory, host, path.read_bytes())


def challenge_bundle(host: str, authorization: str) -> bytes:
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(UTC)
    # DER OCTET STRING containing the 32-byte key authorization digest.
    digest = b"\x04\x20" + hashlib.sha256(authorization.encode("ascii")).digest()
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Ferelix ACME")])
    cert = (
        x509
        .CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([identifier(host)]), critical=False)
        .add_extension(x509.UnrecognizedExtension(ACME_IDENTIFIER, digest), critical=True)
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(PEM) + private_bytes(key)


def account(directory: Path) -> client.ClientV2:
    path = directory / "account.pem"
    if not path.exists():
        atomic_write(path, private_bytes(ec.generate_private_key(ec.SECP256R1())))
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise TypeError("Invalid ACME account")
    net = client.ClientNetwork(JWKEC(key=key), alg=ES256, timeout=10, user_agent="Ferelix")
    api = client.ClientV2(client.ClientV2.get_directory(DIRECTORY, net), net)
    try:
        api.new_account(messages.NewRegistration.from_data(terms_of_service_agreed=True))
    except errors.ConflictError as existing:
        net.account = messages.RegistrationResource(uri=existing.location)
    return api


@dataclass
class Order:
    api: client.ClientV2
    resource: messages.OrderResource
    key: ec.EllipticCurvePrivateKey
    challenge: messages.ChallengeBody | None
    response: AlpnResponse | None
    context: ssl.SSLContext | None

    def validate(self) -> messages.OrderResource:
        if self.challenge and self.response:
            self.api.answer_challenge(self.challenge, self.response)
        return self.api.poll_authorizations(self.resource, datetime.now() + timedelta(seconds=60))


def start_order(directory: Path, host: str) -> Order:
    api = account(directory)
    key = ec.generate_private_key(ec.SECP256R1())
    san = identifier(host)
    csr = (
        x509
        .CertificateSigningRequestBuilder()
        .subject_name(x509.Name([]))
        .add_extension(x509.SubjectAlternativeName([san]), critical=True)
        .sign(key, hashes.SHA256())
        .public_bytes(PEM)
    )
    resource = api.new_order(csr, profile="shortlived" if isinstance(san, x509.IPAddress) else None)
    (auth,) = cast("tuple[messages.AuthorizationResource, ...]", resource.authorizations)
    if auth.body.identifier.value.lower() != host:
        raise ValueError("Unexpected ACME identifier")
    if auth.body.status == messages.STATUS_VALID:
        return Order(api, resource, key, None, None, None)
    options = cast("tuple[messages.ChallengeBody, ...]", auth.body.challenges)
    challenge = next(c for c in options if c.to_partial_json()["type"] == "tls-alpn-01")
    token = challenge.to_partial_json()["token"]
    if not api.net.key:
        raise ValueError("Missing ACME key")
    authorization = token + "." + b64encode(api.net.key.thumbprint()).decode("ascii")
    ctx = context_from_pem(directory, challenge_bundle(host, authorization), "acme-tls/1")
    return Order(api, resource, key, challenge, AlpnResponse(key_authorization=authorization), ctx)


async def issue(host: str, publish: Callable[[ssl.SSLContext | None], None]) -> Certificate:
    directory = await asyncio.to_thread(private_directory)
    order = await asyncio.to_thread(start_order, directory, host)
    publish(order.context)
    try:
        validated = await asyncio.to_thread(order.validate)
    finally:
        publish(None)
    result = await asyncio.to_thread(order.api.finalize_order, validated, datetime.now() + timedelta(seconds=60))
    bundle = result.fullchain_pem.encode("ascii") + private_bytes(order.key)
    verified = await asyncio.to_thread(certificate, directory, host, bundle)
    await asyncio.to_thread(atomic_write, bundle_path(directory, host), bundle)
    return verified
