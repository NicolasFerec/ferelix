"""Explicit memberships share the existing collection view without changing autoplay."""

from datetime import date, datetime

from app.models import Library, MediaItem, UserItemState
from app.models.metadata import CollectionMember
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
    for library_id, expected in [(test_library.id, {root.id, saga.id}), (other.id, {root.id})]:
        response = await client.get(
            "/api/v1/items", params={"library_id": library_id, "kind": "collection"}, headers=auth_headers
        )
        assert {item["id"] for item in response.json()} == expected
        index = await client.get(
            "/api/v1/items/alphabet", params={"library_id": library_id, "kind": "collection"}, headers=auth_headers
        )
        assert index.status_code == 200
        assert sum(index.json().values()) == len(expected)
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


async def test_collection_size_order(client, db_session, test_library, auth_headers):
    small, large, empty = [
        MediaItem(kind="collection", title=name, metadata_library_id=test_library.id) for name in ("A", "B", "C")
    ]
    other = Library(name="TV", path="/other-tv", library_type="series")
    db_session.add_all([small, large, empty, other])
    await db_session.flush()
    movie = MediaItem(kind="movie", title="Movie", metadata_library_id=test_library.id, collection_id=small.id)
    series = MediaItem(kind="series", title="Series", metadata_library_id=other.id)
    db_session.add_all([movie, series])
    await db_session.flush()
    db_session.add_all([
        CollectionMember(collection_id=small.id, item_id=movie.id),
        CollectionMember(collection_id=large.id, item_id=movie.id),
        CollectionMember(collection_id=large.id, item_id=series.id),
    ])
    await db_session.commit()

    async def titles(sort, **page):
        response = await client.get(
            "/api/v1/items",
            headers=auth_headers,
            params={
                "library_id": test_library.id,
                "kind": "collection",
                "sort": sort,
                **page,
            },
        )
        assert response.status_code == 200, response.text
        return [row["title"] for row in response.json()]

    assert await titles("count") == ["B", "A", "C"]
    assert await titles("count_asc") == ["C", "A", "B"]
    assert await titles("count", skip=1, limit=1) == ["A"]
    other.enabled = False
    await db_session.commit()
    assert await titles("count") == ["A", "B", "C"]
    assert (await client.get("/api/v1/items?kind=movie&sort=count", headers=auth_headers)).status_code == 422


async def test_collection_dates_and_progress(
    client, db_session, test_library, test_user, auth_headers, admin_auth_headers
):
    def item(kind, title, **values):
        entry = MediaItem(kind=kind, title=title, metadata_library_id=test_library.id, **values)
        db_session.add(entry)
        return entry

    full, partial, unseen, _empty = [item("collection", title) for title in ("Full", "Partial", "Unseen", "Empty")]
    series = item("series", "TV")
    await db_session.flush()
    movie = item(
        "movie", "Film", collection_id=full.id, release_date=date(2000, 1, 1), first_available_at=datetime(2023, 1, 1)
    )
    item(
        "movie", "New", collection_id=unseen.id, release_date=date(2020, 1, 1), first_available_at=datetime(2021, 1, 1)
    )
    episode = item(
        "episode", "Pilot", series_id=series.id, release_date=date(2010, 1, 1), first_available_at=datetime(2022, 1, 1)
    )
    item("episode", "Second", series_id=series.id, release_date=date(2011, 1, 1))
    item("episode", "Future", series_id=series.id, release_date=date.max)
    await db_session.flush()
    db_session.add_all([
        CollectionMember(collection_id=partial.id, item_id=series.id),
        CollectionMember(collection_id=partial.id, item_id=episode.id),
        UserItemState(user_id=test_user.id, item_id=movie.id, watched=True),
        UserItemState(user_id=test_user.id, item_id=episode.id, watched=True),
    ])
    await db_session.commit()

    async def titles(sort, headers=auth_headers):
        response = await client.get("/api/v1/items", headers=headers, params={"kind": "collection", "sort": sort})
        assert response.status_code == 200, response.text
        return [row["title"] for row in response.json()]

    assert await titles("latest_added") == ["Full", "Partial", "Unseen", "Empty"]
    assert await titles("latest_added_asc") == ["Unseen", "Partial", "Full", "Empty"]
    assert await titles("latest_release") == ["Unseen", "Partial", "Full", "Empty"]
    assert await titles("latest_release_asc") == ["Full", "Partial", "Unseen", "Empty"]
    for sort, expected in [
        ("progress", [1, 0.5, 0, None]),
        ("count", [2, 1, 1, 0]),
        ("latest_release", ["2020-01-01", "2011-01-01", "2000-01-01", None]),
    ]:
        response = await client.get("/api/v1/items", headers=auth_headers, params={"kind": "collection", "sort": sort})
        assert [card["sort_value"] for card in response.json()] == expected
    assert await titles("progress") == ["Full", "Partial", "Unseen", "Empty"]
    assert await titles("progress_asc") == ["Unseen", "Partial", "Full", "Empty"]
    assert await titles("progress_asc", admin_auth_headers) == ["Full", "Partial", "Unseen", "Empty"]
