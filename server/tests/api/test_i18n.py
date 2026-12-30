"""Language negotiation should not alter the API error contract."""

import ast
import re
from pathlib import Path

import pytest

from app.i18n import FRENCH, french_error


@pytest.mark.parametrize(
    ("header", "language", "text"),
    [
        ("fr-CA, en;q=0.8", "fr", "Droits d'administration requis"),
        ("en;q=0.4, fr-FR;q=0.9", "fr", "Droits d'administration requis"),
        ("fr;q=0, en", "en", "Admin privileges required"),
        ("de", "en", "Admin privileges required"),
    ],
)
async def test_localized_error(client, auth_headers, header, language, text):
    response = await client.get("/api/v1/dashboard/recovery", headers={**auth_headers, "Accept-Language": header})
    assert response.status_code == 403
    assert response.headers["content-language"] == language
    assert "Accept-Language" in response.headers["vary"]
    assert response.json() == {"detail": text}


async def test_localized_validation(client):
    response = await client.post("/api/v1/auth/login", json={}, headers={"Accept-Language": "fr"})
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["msg"] == "Champ obligatoire"
    assert error["type"] == "missing"
    assert set(error) == {"loc", "type", "msg"}


def test_dynamic_errors():
    assert french_error("Job 'library' not found", 404) == "Tâche « library » introuvable"
    assert french_error("Path does not exist: D:\\films", 404) == "Chemin introuvable : D:\\films"


def test_api_error_catalogue():
    for path in (Path(__file__).parents[2] / "app").rglob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(call, ast.Call) or getattr(call.func, "id", None) != "HTTPException":
                continue
            detail = next((kw.value for kw in call.keywords if kw.arg == "detail"), None)
            if detail is None and len(call.args) > 1:
                detail = call.args[1]
            if isinstance(detail, ast.Constant) and isinstance(detail.value, str):
                assert FRENCH.get(detail.value), (path, detail.value)
    for message in FRENCH.values():
        assert not re.search(r"\b(tu|toi|ton|ta|tes|te)\b|\bt['\u2019]\w", message, re.IGNORECASE), message
