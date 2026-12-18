"""IPv4 gateway discovery and short-lived TCP leases for the local HTTPS proxy."""

import http.client
import os
import re
import secrets
import socket
import struct
import subprocess
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv6Address, ip_network
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import ifaddr

LIFETIME = 600
TIMEOUT = 2
LAN = [ip_network(network) for network in ("192.168.0.0/16", "10.0.0.0/8", "172.16.0.0/12")]


class Problem(Exception):
    """Stable diagnostic code translated by the admin client."""


def default_gateway() -> str:
    routes = []
    if os.name == "nt":
        command = Path(os.environ["SYSTEMROOT"]) / "System32" / "route.exe"
        output = subprocess.check_output([str(command), "PRINT", "-4"], timeout=4)
        for line in output.decode("ascii", "ignore").splitlines():
            parts = line.split()
            if len(parts) == 5 and parts[:2] == ["0.0.0.0", "0.0.0.0"]:
                routes.append((int(parts[4]), parts[2]))
    else:
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            parts = line.split()
            if parts[1] == "00000000" and parts[7] == "00000000" and int(parts[3], 16) & 3 == 3:
                routes.append((int(parts[6]), socket.inet_ntoa(bytes.fromhex(parts[2])[::-1])))
    if not routes:
        raise Problem("gateway")
    return min(routes)[1]


def network() -> tuple[str, str]:
    if (
        Path("/.dockerenv").exists() or Path("/run/.containerenv").exists() or os.getenv("FERELIX_CONTAINER")
    ) and os.getenv("FERELIX_HOST_NETWORK") != "1":
        raise Problem("bridge")
    gateway = str(IPv4Address(default_gateway()))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((gateway, 5351))
        local = sock.getsockname()[0]
    for adapter in ifaddr.get_adapters():
        for ip in adapter.ips:
            if (
                ip.ip == local
                and any(IPv4Address(local) in net for net in LAN)
                and IPv4Address(gateway) in ip_network(f"{local}/{ip.network_prefix}", strict=False)
                and gateway != local
            ):
                return local, gateway
    raise Problem("gateway")


@dataclass(frozen=True)
class Target:
    local: str
    gateway: str
    port: int
    public: int

    def request(self, port: int, data: bytes) -> bytes:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(TIMEOUT)
            sock.bind((self.local, 0))
            if port == 1900:
                # UPnP 1.0 devices often only listen for multicast M-SEARCH.
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(self.local))
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                sock.sendto(data, ("239.255.255.250", port))
                deadline = time.monotonic() + TIMEOUT
                while (remaining := deadline - time.monotonic()) > 0:
                    sock.settimeout(remaining)
                    reply, sender = sock.recvfrom(8192)
                    if sender[0] == self.gateway:
                        return reply
                raise TimeoutError
            sock.connect((self.gateway, port))
            sock.send(data)
            return sock.recv(8192)


def xml_request(target: Target, url: str, body: bytes | None = None, action: str = "") -> ET.Element:
    parsed = urlsplit(url)
    if parsed.scheme != "http" or parsed.hostname != target.gateway or parsed.username is not None or parsed.fragment:
        raise Problem("gateway")
    conn = http.client.HTTPConnection(
        target.gateway, parsed.port or 80, timeout=TIMEOUT, source_address=(target.local, 0)
    )
    try:
        headers = {"SOAPAction": f'"{action}"', "Content-Type": 'text/xml; charset="utf-8"'} if body else {}
        conn.request(
            "POST" if body else "GET", parsed.path + ("?" + parsed.query if parsed.query else ""), body, headers
        )
        response = conn.getresponse()
        data = response.read(262145)
        if len(data) > 262144 or b"<!" in data.replace(b"<!--", b"").replace(b"<![CDATA[", b"") or b"\0" in data:
            raise Problem("gateway")
        root = ET.fromstring(data)
        if response.status != 200 and root.find(".//{*}errorCode") is None:
            raise Problem("gateway")
        return root
    finally:
        conn.close()


@dataclass
class IGD:
    target: Target
    url: str
    service: str
    marker: str = field(default_factory=lambda: "Ferelix-" + secrets.token_hex(10))
    address: str = ""
    lifetime: int = LIFETIME

    def call(self, name: str, **args: object) -> dict[str, str]:
        values = "".join(f"<New{k}>{v}</New{k}>" for k, v in args.items())
        body = (
            f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{name} xmlns:u="{self.service}">{values}</u:{name}></s:Body></s:Envelope>'
        )
        root = xml_request(self.target, self.url, body.encode(), f"{self.service}#{name}")
        code = root.findtext(".//{*}errorCode")
        if code:
            raise Problem({"714": "absent", "718": "conflict", "725": "permanent"}.get(code, "gateway"))
        result = root.find(f".//{{{self.service}}}{name}Response")
        if result is None:
            raise Problem("gateway")
        return {node.tag.split("}")[-1]: node.text or "" for node in result}

    @property
    def key(self):
        return {"RemoteHost": "", "ExternalPort": self.target.public, "Protocol": "TCP"}

    def owned(self, *, verify: bool = False) -> bool:
        try:
            row = self.call("GetSpecificPortMappingEntry", **self.key)
        except Problem as exc:
            if str(exc) == "absent":
                return False
            raise
        if (row.get("NewPortMappingDescription"), row.get("NewInternalClient"), row.get("NewInternalPort")) != (
            self.marker,
            self.target.local,
            str(self.target.port),
        ):
            raise Problem("conflict")
        if verify:
            self.lifetime = int(row["NewLeaseDuration"])
            if self.lifetime == 0:
                raise Problem("permanent")
            if self.lifetime < 30 or row.get("NewEnabled") not in ("1", "true"):
                raise Problem("gateway")
        return True

    def renew(self):
        self.address = str(IPv4Address(self.call("GetExternalIPAddress")["NewExternalIPAddress"]))
        if not public_ip(self.address):
            raise Problem("nat")
        self.owned()
        self.call(
            "AddPortMapping",
            **self.key,
            InternalPort=self.target.port,
            InternalClient=self.target.local,
            Enabled=1,
            PortMappingDescription=self.marker,
            LeaseDuration=LIFETIME,
        )
        if not self.owned(verify=True):
            raise Problem("gateway")

    def remove(self):
        if self.owned():
            self.call("DeletePortMapping", **self.key)


def public_ip(address: str) -> bool:
    ip = IPv4Address(address)
    return ip.is_global and not ip.is_multicast


def discover(target: Target) -> IGD | None:
    try:
        response = target.request(
            1900,
            (
                b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 1\r\nST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n'
            ),
        )
    except OSError:
        return None
    match = re.search(rb"(?im)^location:[ \t]*(\S+)", response)
    if not match:
        return None
    url = match[1].decode("ascii")
    root = xml_request(target, url)
    for service in root.iterfind(".//{*}service"):
        kind = service.findtext("{*}serviceType") or ""
        path = service.findtext("{*}controlURL")
        if path and re.fullmatch(r"urn:schemas-upnp-org:service:WAN(IP|PPP)Connection:[12]", kind):
            return IGD(target, urljoin(root.findtext("{*}URLBase") or url, path), kind)
    return None


@dataclass
class PCP:
    target: Target
    nonce: bytes = field(default_factory=lambda: secrets.token_bytes(12))
    address: str = ""
    lifetime: int = LIFETIME

    confirmed: bool = False

    def map(self, seconds: int):
        t = self.target
        header = struct.pack("!BBHI16s", 2, 1, 0, seconds, IPv6Address("::ffff:" + t.local).packed)
        identity = self.nonce + struct.pack("!B3xH", 6, t.port)
        # RFC 6887 section 5 distinguishes an unspecified IPv4 address from IPv6 ::.
        suggested = IPv6Address("::ffff:" + (self.address or "0.0.0.0")).packed
        # PREFER_FAILURE forbids silently choosing another external port.
        request = header + identity + struct.pack("!H16s", t.public, suggested) + (b"\x02\0\0\0" if seconds else b"")
        data = t.request(5351, request)
        if len(data) < 24 or data[:2] != b"\x02\x81":
            raise Problem("unsupported")
        if data[3] in (2, 11, 12):
            raise Problem("conflict")
        if data[3] or len(data) < 60 or data[24:42] != identity or data[42:44] != request[42:44]:
            raise Problem("gateway")
        self.lifetime = int.from_bytes(data[4:8], "big")
        if seconds:
            self.confirmed = True
            ip = IPv6Address(data[44:60]).ipv4_mapped
            if not ip or self.lifetime < 30:
                raise Problem("gateway")
            self.address = str(ip)
        elif self.lifetime:
            raise Problem("gateway")

    def renew(self):
        self.map(LIFETIME)

    def remove(self):
        if self.confirmed:
            self.map(0)
            self.confirmed = False


def select_gateway(target: Target) -> IGD | PCP:
    if igd := discover(target):
        return igd
    # PCP ANNOUNCE first. NAT-PMP has no ownership token, so only query its WAN IP.
    try:
        reply = target.request(5351, b"\x02\0" + bytes(6) + IPv6Address("::ffff:" + target.local).packed)
        if len(reply) >= 24 and reply[:4] == b"\x02\x80\0\0":
            return PCP(target)
    except OSError:
        pass
    if address := nat_pmp_address(target):
        raise Problem("pmp" if public_ip(address) else "nat")
    raise Problem("unsupported")


def nat_pmp_address(target: Target) -> str | None:
    try:
        reply = target.request(5351, b"\0\0")
        if len(reply) == 12 and reply[:4] == b"\0\x80\0\0":
            return socket.inet_ntoa(reply[8:])
    except OSError:
        pass
    return None


def preview_address() -> str | None:
    """Read the gateway WAN address without requesting or changing a lease."""
    try:
        target = Target(*network(), port=0, public=0)
    except Problem, OSError, ValueError, KeyError, subprocess.SubprocessError:
        return None
    try:
        if igd := discover(target):
            address = igd.call("GetExternalIPAddress")["NewExternalIPAddress"]
            return address if public_ip(address) else None
    except Problem, OSError, ValueError, KeyError, ET.ParseError, http.client.HTTPException:
        pass
    address = nat_pmp_address(target)
    return address if address and public_ip(address) else None
