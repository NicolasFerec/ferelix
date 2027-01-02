from unittest.mock import Mock

import pytest

from app.services import native_startup

URL = "/api/v1/dashboard/startup"


@pytest.mark.asyncio
async def test_startup_is_admin_only(client, auth_headers):
    assert (await client.get(URL, headers=auth_headers)).status_code == 403
    assert (await client.put(URL, headers=auth_headers, json={"enabled": True})).status_code == 403


@pytest.mark.asyncio
async def test_startup_hidden_outside_native_install(client, admin_auth_headers, monkeypatch):
    monkeypatch.delenv("FERELIX_SYSTEMD", raising=False)
    monkeypatch.delenv("FERELIX_WINDOWS_DATA", raising=False)
    assert (await client.get(URL, headers=admin_auth_headers)).json() is None
    response = await client.put(URL, headers=admin_auth_headers, json={"enabled": True})
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_startup_reads_back_system_policy(client, admin_auth_headers, monkeypatch):
    monkeypatch.setenv("FERELIX_SYSTEMD", "1")
    policy = Mock(side_effect=[True, False, False, OSError()])
    monkeypatch.setattr(native_startup, "linux_startup", policy)
    assert (await client.get(URL, headers=admin_auth_headers)).json() == {"enabled": True}
    response = await client.put(URL, headers=admin_auth_headers, json={"enabled": False})
    assert response.json() == {"enabled": False}
    policy.assert_called_with(False)
    for _ in range(2):
        response = await client.put(URL, headers=admin_auth_headers, json={"enabled": True})
        assert response.status_code == 503
    response = await client.put(URL, headers=admin_auth_headers, json={"enabled": "true"})
    assert response.status_code == 422
