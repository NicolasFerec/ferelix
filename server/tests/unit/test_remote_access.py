"""Simulated gateways only. Never send discovery packets from these tests."""

import socket
import ssl
import xml.etree.ElementTree as ET
from ipaddress import IPv6Address
from typing import cast
from unittest.mock import Mock, call

import pytest

from app.services import gateway as gw
from app.services import remote_access as remote

TARGET = gw.Target("192.168.1.3", "192.168.1.1", 8443, 443)
CONFIG = remote.RemoteConfig(enabled=True, automatic=True, domain="media.example.org", proxy_port=8443)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(gw.Target, "request", Mock(side_effect=AssertionError))
    monkeypatch.setattr(socket, "create_connection", Mock(side_effect=AssertionError))
    monkeypatch.setattr(remote, "network", Mock(return_value=(TARGET.local, TARGET.gateway)))


@pytest.fixture
def router(monkeypatch):
    row = {}

    def soap(name, **args):
        if name == "GetExternalIPAddress":
            return {"NewExternalIPAddress": "1.2.3.4"}
        assert args["Protocol"] == "TCP" and args["ExternalPort"] == 443
        if name == "GetSpecificPortMappingEntry":
            if not row:
                raise gw.Problem("absent")
            return row
        if name == "AddPortMapping":
            assert args["LeaseDuration"] == 600
            row.update({"New" + k: str(v) for k, v in args.items()})
        elif name == "DeletePortMapping":
            row.clear()
        else:
            pytest.fail(name)
        return {}

    lease = gw.IGD(TARGET, "", "")
    monkeypatch.setattr(lease, "call", Mock(side_effect=soap))
    monkeypatch.setattr(remote, "select_gateway", Mock(return_value=lease))
    monkeypatch.setattr(remote, "verify_proxy", Mock())
    return row, lease


async def test_renew_reboot_and_disable(router):
    row, lease = router
    service = remote.RemoteAccess()
    await service.reconcile(CONFIG, True)
    assert service.status.state == "mapped"
    assert row["NewInternalPort"] == "8443" and row["NewInternalClient"] == TARGET.local
    await service.reconcile(CONFIG, True)
    row.clear()
    await service.reconcile(CONFIG, True)
    assert row and sum(c.args[0] == "AddPortMapping" for c in lease.call.call_args_list) == 3
    await service.reconcile(remote.RemoteConfig(), True)
    assert not row and not service.lease


async def test_no_admin_or_manual(router):
    service = remote.RemoteAccess()
    await service.reconcile(CONFIG, False)
    cast("Mock", remote.network).assert_not_called()
    await service.reconcile(CONFIG.model_copy(update={"automatic": False}), True)
    cast("Mock", remote.select_gateway).assert_not_called()
    assert service.status.state == "manual"


async def test_proxy_failure_and_admin_removal(router):
    row, _ = router
    service = remote.RemoteAccess()
    await service.reconcile(CONFIG, True)
    await service.reconcile(CONFIG, False)
    assert not row
    cast("Mock", remote.verify_proxy).side_effect = gw.Problem("proxy")
    await service.reconcile(CONFIG, True)
    assert service.status.state == "proxy" and not row


async def test_network_change(router):
    row, _ = router
    service = remote.RemoteAccess()
    await service.reconcile(CONFIG, True)
    cast("Mock", remote.network).return_value = ("10.0.0.2", "10.0.0.1")
    cast("Mock", remote.select_gateway).side_effect = gw.Problem("unsupported")
    await service.reconcile(CONFIG, True)
    assert not row and service.status.local == "10.0.0.2"


async def test_conflict_even_same_endpoint(router):
    row, lease = router
    service = remote.RemoteAccess()
    await service.reconcile(CONFIG, True)
    row["NewPortMappingDescription"] = "Other"
    lease.call.reset_mock()
    await service.reconcile(CONFIG, True)
    await service.release()
    assert service.status.state == "conflict"
    assert row["NewPortMappingDescription"] == "Other"
    assert all(c.args[0].startswith("Get") for c in lease.call.call_args_list)


def test_pcp_nonce_tcp_prefer_failure_and_delete(monkeypatch):
    def reply(port, data):
        assert port == 5351 and data[36] == 6 and data[40:44] == b"\x20\xfb\x01\xbb"
        return b"\x02\x81\0\0" + data[4:8] + bytes(16) + data[24:44] + IPv6Address("::ffff:1.2.3.4").packed

    request = Mock(side_effect=reply)
    monkeypatch.setattr(gw.Target, "request", request)
    lease = gw.PCP(TARGET)
    lease.renew()
    assert lease.address == "1.2.3.4"
    assert request.call_args.args[1][44:60] == IPv6Address("::ffff:0.0.0.0").packed
    lease.renew()
    assert request.call_args.args[1][44:60] == IPv6Address("::ffff:1.2.3.4").packed
    assert request.call_args.args[1][60:] == b"\x02\0\0\0"
    lease.remove()
    assert request.call_args.args[1][44:60] == IPv6Address("::ffff:1.2.3.4").packed
    assert request.call_args.args[1][4:8] == bytes(4)
    assert request.call_args.args[1][24:36] == lease.nonce
    request.side_effect = lambda p, d: reply(p, d)[:24] + bytes(12) + reply(p, d)[36:]
    with pytest.raises(gw.Problem):
        lease.renew()


@pytest.mark.parametrize(("address", "reason"), [("100.64.1.1", "nat"), ("1.2.3.4", "pmp")])
def test_nat_pmp_read_only(monkeypatch, address, reason):
    request = Mock(side_effect=[TimeoutError(), TimeoutError(), b"\0\x80" + bytes(6) + socket.inet_aton(address)])
    monkeypatch.setattr(gw.Target, "request", request)
    with pytest.raises(gw.Problem, match=reason):
        gw.select_gateway(TARGET)
    assert request.call_args == call(5351, b"\0\0")


def test_igd_discovery_scoped_to_gateway(monkeypatch):
    monkeypatch.setattr(gw.Target, "request", Mock(return_value=b"LOCATION: http://192.168.1.1:5000/root.xml\r\n"))
    with pytest.raises(gw.Problem):
        gw.xml_request(TARGET, "http://127.0.0.1:8005/")
    monkeypatch.setattr(
        gw,
        "xml_request",
        Mock(
            return_value=ET.fromstring(
                '<root xmlns="urn:schemas-upnp-org:device-1-0"><service><serviceType>urn:schemas-upnp-org:service:WANIPConnection:2</serviceType><controlURL>/control</controlURL></service></root>'
            )
        ),
    )
    service = gw.discover(TARGET)
    assert service and service.url == "http://192.168.1.1:5000/control"


def test_reject_plain_http(monkeypatch):
    monkeypatch.setattr(socket, "create_connection", Mock(side_effect=ssl.SSLError()))
    with pytest.raises(gw.Problem, match="proxy"):
        remote.verify_proxy(CONFIG, TARGET.local)
    cast("Mock", socket.create_connection).assert_called_once_with((TARGET.local, 8443), timeout=4)


async def test_shutdown(router):
    row, lease = router
    service = remote.RemoteAccess()
    lease.renew()
    service.lease = lease
    service.stopping = True
    await service.run()
    assert not row


async def test_admin_api(client, admin_auth_headers, auth_headers, monkeypatch, router):
    from app.main import app

    monkeypatch.setattr(app.state, "remote", remote.RemoteAccess(), raising=False)
    url = "/api/v1/remote"
    assert (await client.get(url, headers=auth_headers)).status_code == 403
    assert (await client.put(url, headers=auth_headers, json={})).status_code == 403
    assert (await client.post(url + "/test", headers=auth_headers)).status_code == 403
    monkeypatch.setattr(gw, "network", Mock(return_value=(TARGET.local, TARGET.gateway)))
    monkeypatch.setattr(gw, "discover", Mock(return_value=router[1]))
    assert (await client.post(url + "/preview", headers=auth_headers)).status_code == 403
    cast("Mock", gw.network).assert_not_called()
    assert (await client.post(url + "/preview", headers=admin_auth_headers)).json() == "1.2.3.4"
    assert not router[0]
    assert not (await client.get(url, headers=admin_auth_headers)).json()["config"]["enabled"]
    for bad in [{"domain": "http://x.org"}, {"public_port": 65536}, {"proxy_port": 0}, {"enabled": True}]:
        assert (await client.put(url, json=bad, headers=admin_auth_headers)).status_code == 422
    data = CONFIG.model_dump()
    assert (await client.put(url, json=data, headers=admin_auth_headers)).status_code == 200
    assert (await client.get(url, headers=admin_auth_headers)).json()["config"] == data
    assert (await client.post(url + "/test", headers=admin_auth_headers)).json()["status"]["state"] == "mapped"
    lease = app.state.remote.lease
    assert lease is not None
    data["discovery_enabled"] = True
    assert (await client.put(url, json=data, headers=admin_auth_headers)).status_code == 200
    assert app.state.remote.lease is lease
    assert app.state.remote.discovery_config.discovery_enabled
    await client.put(url, json={}, headers=admin_auth_headers)
    assert not router[0]


def test_silent_permanent_lease_is_rejected(router):
    row, lease = router
    lease.renew()
    row["NewLeaseDuration"] = "0"
    with pytest.raises(gw.Problem, match="permanent"):
        lease.owned(verify=True)
    lease.remove()
    assert not row


def test_pcp_unknown_nonce_never_deleted(monkeypatch):
    request = Mock(return_value=b"\x02\x81" + bytes(58))
    monkeypatch.setattr(gw.Target, "request", request)
    lease = gw.PCP(TARGET)
    with pytest.raises(gw.Problem):
        lease.renew()
    lease.remove()
    request.assert_called_once()


@pytest.mark.parametrize(
    ("matches", "plain_status", "accepted"), [(True, 400, True), (True, 200, False), (False, 400, False)]
)
def test_tls_identity_and_mixed_protocol(monkeypatch, matches, plain_status, accepted):
    from unittest.mock import MagicMock

    nonce = "abc"
    monkeypatch.setattr(remote.secrets, "token_hex", Mock(return_value=nonce))
    monkeypatch.setattr(socket, "create_connection", MagicMock())
    tls = MagicMock()
    monkeypatch.setattr(ssl, "create_default_context", Mock(return_value=tls))
    secure = MagicMock()
    secure.getresponse.return_value.status = 200
    secure.getresponse.return_value.read.return_value = remote.proof(nonce if matches else "other").encode()
    plain = MagicMock()
    plain.getresponse.return_value.status = plain_status
    monkeypatch.setattr(remote.http.client, "HTTPConnection", Mock(side_effect=[secure, plain]))
    if accepted:
        remote.verify_proxy(CONFIG, TARGET.local)
    else:
        with pytest.raises(gw.Problem, match="proxy"):
            remote.verify_proxy(CONFIG, TARGET.local)
    assert tls.wrap_socket.call_args.kwargs["server_hostname"] == CONFIG.domain
    assert secure.request.call_args.kwargs["headers"]["Host"] == CONFIG.domain


def test_bridge_never_probes_gateway(monkeypatch):
    monkeypatch.setenv("FERELIX_CONTAINER", "1")
    monkeypatch.delenv("FERELIX_HOST_NETWORK", raising=False)
    monkeypatch.setattr(gw, "default_gateway", Mock(side_effect=AssertionError))
    with pytest.raises(gw.Problem, match="bridge"):
        gw.network()


def test_linux_default_route(monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(
        Path,
        "read_text",
        Mock(
            return_value="header\neth1 00000000 0100000A 0003 0 0 50 00000000\neth0 00000000 0101A8C0 0003 0 0 10 00000000"
        ),
    )
    if gw.os.name != "nt":
        assert gw.default_gateway() == TARGET.gateway


@pytest.mark.parametrize(("address", "expected"), [("1.2.3.4", "1.2.3.4"), ("100.64.5.6", None), ("10.0.0.1", None)])
def test_preview_only_reads_the_igd_address(monkeypatch, address, expected):
    monkeypatch.setattr(gw, "network", Mock(return_value=(TARGET.local, TARGET.gateway)))
    igd = Mock()
    igd.call.return_value = {"NewExternalIPAddress": address}
    monkeypatch.setattr(gw, "discover", Mock(return_value=igd))
    assert gw.preview_address() == expected
    assert igd.method_calls == [call.call("GetExternalIPAddress")]


@pytest.mark.parametrize("address", ["1.2.3.4", "100.64.0.2"])
def test_preview_nat_pmp_never_maps(monkeypatch, address):
    monkeypatch.setattr(gw, "network", Mock(return_value=(TARGET.local, TARGET.gateway)))
    monkeypatch.setattr(gw, "discover", Mock(return_value=None))
    request = Mock(return_value=b"\0\x80" + bytes(6) + socket.inet_aton(address))
    monkeypatch.setattr(gw.Target, "request", request)
    assert gw.preview_address() == ("1.2.3.4" if address == "1.2.3.4" else None)
    request.assert_called_once_with(5351, b"\0\0")


def test_preview_isolated_network(monkeypatch):
    monkeypatch.setattr(gw, "network", Mock(side_effect=gw.Problem("bridge")))
    assert gw.preview_address() is None
