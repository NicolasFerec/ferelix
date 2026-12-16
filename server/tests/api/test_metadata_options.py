import io
import json
from unittest.mock import AsyncMock

import pytest
from PIL import Image
from sqlalchemy import select

from app.models.metadata import Artwork, MediaItem
from app.services.metadata import editor_options

ROOT = "/api/v1/dashboard/metadata"


def png():
    buffer = io.BytesIO()
    Image.new("RGB", (10, 10), "blue").save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def provider(monkeypatch, tmp_path):
    def get(path):
        assert path == "movie/603/images"
        return {
            "posters": [
                {"file_path": "/a.jpg", "iso_639_1": "en"},
                {"file_path": "/b.jpg", "iso_639_1": "fr"},
                {"file_path": "/b.jpg", "iso_639_1": "fr"},
                {"file_path": "//bad.host/x.jpg"},
            ],
            "backdrops": [{"file_path": "/c.jpg"}],
        }

    def fetch(_, url):
        assert url == "https://image.tmdb.org/t/p/original/b.jpg"
        return png()

    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    monkeypatch.setattr(editor_options, "tmdb_token", lambda: "test")
    monkeypatch.setattr(editor_options.TMDB, "get", AsyncMock(side_effect=get))
    monkeypatch.setattr(editor_options, "paced_download", AsyncMock(side_effect=fetch))


async def test_gallery_and_combined_save(client, db_session, admin_auth_headers, auth_headers, provider):
    item = MediaItem(kind="movie", title="Matrix", provider_ids={"tmdb": "603"}, metadata_locale="fr-FR")
    db_session.add(item)
    await db_session.commit()
    path = f"{ROOT}/items/{item.id}"
    assert (await client.get(path + "/artwork-options", headers=auth_headers)).status_code == 403
    response = await client.get(path + "/artwork-options", headers=admin_auth_headers)
    assert [o["path"] for o in response.json() if o["role"] == "poster"] == ["/b.jpg", "/a.jpg"]
    patch = {"expected_revision": 0, "changes": {"title": "New"}, "artwork": {"poster": "/c.jpg"}}
    assert (await client.patch(path, json=patch, headers=admin_auth_headers)).status_code == 422
    patch["artwork"] = {"poster": "/b.jpg"}
    for data, code in [(b"invalid", 422), (png(), 200)]:
        response = await client.post(
            path + "/edit",
            headers=admin_auth_headers,
            data={"payload": json.dumps(patch)},
            files={"backdrop": ("image.png", data, "image/png")},
        )
        assert response.status_code == code
    result = response.json()
    assert result["revision"] == 1 and result["title"] == "New"
    assert result["locked_fields"] == ["backdrop", "poster", "title"]
    assert set(await db_session.scalars(select(Artwork.role).where(Artwork.item_id == item.id))) == {
        "poster",
        "backdrop",
    }
    assert (await client.patch(path, json=patch, headers=admin_auth_headers)).status_code == 409


async def test_suggest_catalogue_values(client, db_session, admin_auth_headers):
    for _ in range(2):
        db_session.add(
            MediaItem(
                kind="movie",
                genres=[{"name": "Drama"}],
                countries=["FR"],
                credits=[{"group": "director", "name": "Jane"}, {"group": "cast", "name": "Jack"}],
            )
        )
    await db_session.commit()
    for field, q, expected in [
        ("genres", "dra", ["Drama"]),
        ("countries", "", ["FR"]),
        ("directors", "ja", ["Jane"]),
        ("cast", "Ja", ["Jack"]),
        ("genres", "%", []),
    ]:
        response = await client.get(ROOT + "/suggestions", params={"field": field, "q": q}, headers=admin_auth_headers)
        assert response.json() == expected


async def test_episode_stills_and_current_artwork(db_session, monkeypatch):
    series = MediaItem(kind="series", provider_ids={"tmdb": "1"})
    db_session.add(series)
    await db_session.flush()
    episode = MediaItem(kind="episode", series_id=series.id, season_number=0, episode_number=2)
    db_session.add(episode)
    await db_session.flush()
    db_session.add(
        Artwork(
            item_id=episode.id,
            role="backdrop",
            source="https://image.tmdb.org/t/p/w780/a.jpg",
            path="a.webp",
            sha256="abc",
        )
    )
    await db_session.flush()
    get = AsyncMock(return_value={"stills": [{"file_path": "/a.jpg"}, {"file_path": "/b.jpg"}]})
    monkeypatch.setattr(editor_options, "tmdb_token", lambda: "test")
    monkeypatch.setattr(editor_options.TMDB, "get", get)
    choices = await editor_options.artwork_options(db_session, episode)
    get.assert_awaited_once_with("tv/1/season/0/episode/2/images")
    assert [(o.role, o.path) for o in choices] == [("backdrop", "/b.jpg")]
