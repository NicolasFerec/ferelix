from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import MediaFile, MediaItem, MediaItemFile, MetadataJob
from app.services.metadata import engine

ROOT = "/api/v1/dashboard/metadata"


async def test_remote_preview_and_filtered_search(client, admin_auth_headers, auth_headers, monkeypatch):
    row = {
        "id": 603,
        "title": "Matrix",
        "original_title": "The Matrix",
        "release_date": "1999-03-31",
        "poster_path": "/poster.jpg",
        "overview": "Résumé",
        "runtime": 136,
        "credits": {"crew": [{"job": "Director", "name": "Lana"}, {"job": "Director", "name": "Lilly"}]},
    }
    get = AsyncMock(side_effect=[{"results": [row]}, row])
    monkeypatch.setattr(engine.TMDB, "get", get)
    params = {"kind": "movie", "locale": "fr-FR"}
    response = await client.get(
        f"{ROOT}/search", params={**params, "q": "Matrix", "year": 1999}, headers=admin_auth_headers
    )
    assert response.json()[0]["year"] == 1999
    assert response.json()[0]["runtime"] == 136
    get.assert_awaited_once_with(
        "search/movie", language="fr-FR", query="Matrix", primary_release_year=1999, include_adult="false"
    )
    params.update(provider="tmdb", provider_id="603")
    assert (await client.get(f"{ROOT}/preview", params=params, headers=auth_headers)).status_code == 403
    response = await client.get(f"{ROOT}/preview", params=params, headers=admin_auth_headers)
    assert response.status_code == 200
    preview = response.json()
    assert preview["title"] == "Matrix" and preview["year"] == 1999
    assert preview["poster_url"].endswith("/poster.jpg") and preview["overview"] == "Résumé"
    assert preview["directors"] == ["Lana", "Lilly"] and preview["runtime"] == 136
    get.assert_awaited_with("movie/603", language="fr-FR", append_to_response="credits")


async def test_series_preview_skips_hierarchy(client, admin_auth_headers, monkeypatch):
    get = AsyncMock(return_value={"id": 5, "name": "Show", "created_by": [{"name": "Creator"}]})
    monkeypatch.setattr(engine.TMDB, "get", get)
    response = await client.get(f"{ROOT}/preview?provider=tmdb&kind=series&provider_id=5", headers=admin_auth_headers)
    assert response.json()["creators"] == ["Creator"]
    get.assert_awaited_once_with("tv/5", language="fr-FR")


@pytest.mark.parametrize("filename", ["Matrix.1999.1080p.mkv", "Matrix (1999)/video.mkv"])
async def test_hint_from_file_or_folder(client, db_session, admin_auth_headers, test_library, filename):
    item = MediaItem(kind="movie", title="Wrong", metadata_library_id=test_library.id)
    file = MediaFile(
        file_path=f"{test_library.path}/{filename}", file_name=filename, file_size=20, file_extension="mkv"
    )
    db_session.add_all([item, file])
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
    await db_session.commit()
    result = (await client.get(f"{ROOT}/items/{item.id}", headers=admin_auth_headers)).json()
    assert (result["search_title"], result["search_year"]) == ("Matrix", 1999)


@pytest.mark.parametrize("kind", ["movie", "series", "collection"])
async def test_detach_and_reidentify(client, db_session, admin_auth_headers, auth_headers, kind):
    item = MediaItem(
        kind=kind,
        title="Local",
        locked_fields=["title"],
        provider_ids={"tmdb": "1", "imdb": "tt123"},
        provider_data={
            "identification_source": "tmdb",
            "last_proposal": {"fields": {"provider_ids": {"tmdb": "1"}}},
            "discovery": {"title": "File"},
        },
    )
    db_session.add(item)
    await db_session.flush()
    job = MetadataJob(item_id=item.id, generation=0)
    db_session.add(job)
    await db_session.commit()
    path = f"{ROOT}/items/{item.id}"
    payload = {"expected_revision": 0}
    assert (await client.post(path + "/detach", json=payload, headers=auth_headers)).status_code == 403
    assert (
        await client.post(path + "/detach", json={"expected_revision": 9}, headers=admin_auth_headers)
    ).status_code == 409
    response = await client.post(path + "/detach", json=payload, headers=admin_auth_headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["provider_ids"] == {} and result["metadata_status"] == "needs_identification"
    assert result["provider_data"] == {"discovery": {"title": "File"}, "detached": True}
    assert result["title"] == "Local" and "title" in result["locked_fields"]
    await db_session.refresh(job)
    assert job.status == "cancelled"
    assert (
        await engine.process_metadata_jobs(session_factory=async_sessionmaker(db_session.bind, expire_on_commit=False))
        == 0
    )
    payload["expected_revision"] = result["revision"]
    assert (await client.post(path + "/refresh", json=payload, headers=admin_auth_headers)).status_code == 422
    response = await client.post(
        path + "/identify", json={**payload, "provider": "tmdb", "provider_id": "2"}, headers=admin_auth_headers
    )
    assert response.status_code == 200
    await db_session.refresh(item)
    assert item.provider_ids == {"tmdb": "2"} and "detached" not in item.provider_data


async def test_manual_search_enriches_only_movies_and_keeps_partial_results(monkeypatch):
    get = AsyncMock(
        side_effect=[
            {"results": [{"id": 1, "title": "Title"}, {"id": 2, "title": "Title"}, {"id": 3, "title": "Title"}]},
            {"id": 1, "runtime": 136},
            engine.ProviderUnavailable("offline"),
            {"id": 999, "runtime": 120},
            {"results": [{"id": 4, "name": "Title"}]},
        ]
    )
    monkeypatch.setattr(engine.TMDB, "get", get)
    movies = await engine.search_metadata("Title", "movie", "fr-FR")
    assert [movie.runtime for movie in movies] == [136, None, None]
    assert get.await_args_list[1].args == ("movie/1",)
    series = await engine.search_metadata("Title", "series", "fr-FR")
    assert series[0].runtime is None
    assert get.await_count == 5


@pytest.mark.parametrize(("kind", "title", "year"), [("movie", "Class of", 1999), ("series", "Paris Police", 1900)])
async def test_ambiguous_search_hint(client, db_session, admin_auth_headers, test_library, kind, title, year):
    name = f"{title} {year}"
    data = {"discovery": {"title": title, "year": year}, "directory": f"{test_library.path}/{name}"}
    item = MediaItem(kind=kind, title=title, metadata_library_id=test_library.id, provider_data=data)
    db_session.add(item)
    if kind == "movie":
        file = MediaFile(
            file_path=f"{test_library.path}/{name}.mkv", file_name=f"{name}.mkv", file_size=20, file_extension="mkv"
        )
        db_session.add(file)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
    await db_session.commit()
    result = (await client.get(f"{ROOT}/items/{item.id}", headers=admin_auth_headers)).json()
    assert (result["search_title"], result["search_year"]) == (name, None)


async def test_managers_admin_only_never_return_key(client, admin_auth_headers, auth_headers, tmp_path, monkeypatch):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    url = f"{ROOT}/managers/sonarr"
    payload = {"url": "http://sonarr:8989", "api_key": "test-private-key", "remote_root": "/media", "local_root": "/tv"}
    assert (await client.put(url, json=payload, headers=auth_headers)).status_code == 403
    result = await client.put(url, json=payload, headers=admin_auth_headers)
    assert result.status_code == 200 and "test-private-key" not in result.text
    result = await client.get(f"{ROOT}/managers", headers=admin_auth_headers)
    assert result.json()["sonarr"]["remote_root"] == "/media" and "api_key" not in result.text
    assert (tmp_path / ".sonarr.json").stat().st_mode & 0o077 == 0
    payload["api_key"] = ""
    assert (await client.put(url, json=payload, headers=admin_auth_headers)).status_code == 200
    payload["url"] = "http://other"
    assert (await client.put(url, json=payload, headers=admin_auth_headers)).status_code == 422
    assert (await client.delete(url, headers=admin_auth_headers)).status_code == 204
    assert not (tmp_path / ".sonarr.json").exists()


async def test_map_season_checks_revision_and_local_seasons(client, admin_auth_headers, auth_headers, db_session):
    item = MediaItem(kind="series", title="This Is England")
    db_session.add(item)
    await db_session.flush()
    db_session.add(MediaItem(kind="season", parent_id=item.id, series_id=item.id, title="S2", season_number=2))
    await db_session.commit()
    url = f"{ROOT}/items/{item.id}/season-mappings"
    mapping = {"local": 2, "tmdb": "42174", "season": 1}
    payload = {"expected_revision": 0, "mappings": [mapping]}
    assert (await client.put(url, json=payload, headers=auth_headers)).status_code == 403
    for invalid in [[mapping, mapping], [{**mapping, "local": 3}]]:
        assert (
            await client.put(url, json={**payload, "mappings": invalid}, headers=admin_auth_headers)
        ).status_code == 422
    result = await client.put(url, json=payload, headers=admin_auth_headers)
    assert result.status_code == 200 and result.json()["status"] == "pending"
    await db_session.refresh(item)
    assert item.provider_data["season_mappings"] == [mapping]
    assert (await client.put(url, json=payload, headers=admin_auth_headers)).status_code == 409
