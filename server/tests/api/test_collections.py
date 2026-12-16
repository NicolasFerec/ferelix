"""Explicit memberships share the existing collection view without changing autoplay."""

from app.models import Library, MediaItem
from app.services.metadata.merge import _save_collection
from app.services.metadata.types import MetadataProposal
from app.services.viewing import bulk_targets

ROOT = "/api/v1/dashboard/metadata/items"


async def test_mixed_memberships(client, db_session, test_library, admin_auth_headers, auth_headers):
    other = Library(name="TV", path="/other-tv", library_type="series")
    saga = MediaItem(kind="collection", title="Saga", metadata_library_id=test_library.id)
    db_session.add_all([other, saga])
    await db_session.flush()
    movie = MediaItem(kind="movie", title="Movie", metadata_library_id=test_library.id, collection_id=saga.id)
    series = MediaItem(kind="series", title="Series", metadata_library_id=other.id)
    db_session.add_all([movie, series])
    await db_session.flush()
    season = MediaItem(
        kind="season", title="Season", metadata_library_id=other.id, parent_id=series.id, series_id=series.id
    )
    db_session.add(season)
    await db_session.flush()
    episode = MediaItem(
        kind="episode", title="Episode", metadata_library_id=other.id, parent_id=season.id, series_id=series.id
    )
    db_session.add(episode)
    await db_session.commit()

    async def patch(item, choices):
        response = await client.patch(
            f"{ROOT}/{item.id}", headers=admin_auth_headers, json={"expected_revision": 0, "collections": choices}
        )
        assert response.status_code == 200, response.text
        assert "collections" in response.json()["locked_fields"]
        return response.json()["collections"]

    choices = await patch(movie, [{"id": saga.id, "title": "Saga"}, {"title": "Mixed"}, {"title": " MIXED "}])
    mixed, original = choices
    assert original["id"] == saga.id and mixed["title"] == "Mixed"
    assert (await client.get(f"/api/v1/items/{movie.id}", headers=auth_headers)).json()["collections"] == choices
    for member in [series, season, episode]:
        assert await patch(member, [mixed]) == [mixed]
    root = await db_session.get(MediaItem, mixed["id"])
    assert await bulk_targets(db_session, root) == [movie.id, episode.id]
    assert (await client.get(f"/api/v1/items/{root.id}", headers=auth_headers)).status_code == 200

    async def members():
        result = await client.get("/api/v1/items", params={"collection_id": root.id}, headers=auth_headers)
        return {row["kind"] for row in result.json()}

    assert await members() == {"movie", "series", "season", "episode"}
    other.enabled = False
    await db_session.commit()
    assert await members() == {"movie"}
    assert await bulk_targets(db_session, root) == [movie.id]
    await db_session.refresh(movie)
    assert movie.collection_id == saga.id


async def test_removed_saga_stays_removed_until_unlock(client, db_session, test_library, admin_auth_headers):
    saga = MediaItem(kind="collection", title="Saga", metadata_library_id=test_library.id, provider_ids={"tmdb": "1"})
    db_session.add(saga)
    await db_session.flush()
    movie = MediaItem(
        kind="movie",
        title="Film",
        metadata_library_id=test_library.id,
        collection_id=saga.id,
        provider_ids={"tmdb": "2"},
    )
    db_session.add(movie)
    await db_session.commit()
    path = f"{ROOT}/{movie.id}"
    for data in [{"changes": {"provider_ids": {"tmdb": "3"}}}, {"collections": [{"id": movie.id, "title": "Film"}]}]:
        assert (
            await client.patch(path, headers=admin_auth_headers, json={"expected_revision": 0, **data})
        ).status_code == 422
    response = await client.patch(path, headers=admin_auth_headers, json={"expected_revision": 0, "collections": []})
    assert response.status_code == 200
    await db_session.refresh(saga)
    proposal = MetadataProposal(
        "collection",
        {"provider_ids": {"tmdb": "1"}},
        children=[MetadataProposal("movie", {"provider_ids": {"tmdb": "2"}})],
    )
    await _save_collection(db_session, saga, proposal, "unlocked")
    await db_session.commit()
    await db_session.refresh(movie)
    assert movie.collection_id is None
    response = await client.patch(
        path, headers=admin_auth_headers, json={"expected_revision": movie.revision, "locked_fields": []}
    )
    assert response.status_code == 200
    await _save_collection(db_session, saga, proposal, "unlocked")
    await db_session.flush()
    assert movie.collection_id == saga.id
