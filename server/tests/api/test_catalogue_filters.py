import json
from datetime import date, datetime

from app.models import (
    AudioTrack,
    Library,
    MediaFile,
    MediaItem,
    MediaItemFile,
    RecommendationRow,
    UserItemState,
    VideoTrack,
)
from app.models.metadata import ItemRating


async def attach_movie_files(session, library):
    movies = [
        item
        for item in session.new
        if isinstance(item, MediaItem) and item.kind == "movie" and item.metadata_library_id == library.id
    ]
    await session.flush()
    for movie in movies:
        name = f"{movie.id}.mkv"
        file = MediaFile(file_path=f"{library.path}/{name}", file_name=name, file_size=10, file_extension="mkv")
        session.add(file)
        await session.flush()
        session.add(MediaItemFile(item_id=movie.id, media_file_id=file.id))


async def test_dynamic_row_shares_filters_with_alphabet_and_library(
    client, db_session, auth_headers, admin_auth_headers, test_library, test_user
):
    library = test_library.id
    for name, genre, year, score in [
        ("Écho", "Action", 2005, 8),
        ("Alpha", "Comédie", 2006, 9),
        ("Avant", "Action", 1999, 8),
        ("Après", "Action", 2021, 8),
        ("Faible", "Action", 2004, 4),
        ("Autre", "Drame", 2004, 9),
    ]:
        db_session.add(
            MediaItem(
                kind="movie",
                metadata_library_id=library,
                title=name,
                genres=[{"name": genre}],
                release_date=date(year, 1, 1),
                provider_ids={"tmdb": "1"},
                provider_data={"tmdb_score": {"tmdb": "1", "value": score}},
            )
        )
    await attach_movie_files(db_session, test_library)
    await db_session.commit()
    filters = {"genres": ["Action", "Comédie"], "year_from": 2000, "year_to": 2010, "watched": False, "min_score": 75}
    params = {"library_id": library, "kind": "movie"}

    async def get(url, headers=auth_headers, **query):
        result = await client.get("/api/v1/" + url, params=query, headers=headers)
        assert result.status_code == 200, result.text
        return result.json()

    assert await get("items/genres", **params) == ["Action", "Comédie", "Drame"]
    assert await get("items/alphabet", **params, **filters) == {"A": 1, "E": 1}
    by_release = await get("items", **params, **filters, sort="release")
    assert [card["sort_value"] for card in by_release] == ["2006-01-01", "2005-01-01"]
    cards = await get("items", **params, **filters, sort="title_desc")
    assert [card["title"] for card in cards] == ["Écho", "Alpha"]
    url = f"/api/v1/dashboard/libraries/{library}/recommendation-rows"
    row = {
        "library_id": library,
        "name": "Test",
        "visible_on_homepage": True,
        "visible_on_recommend": True,
        "filter_criteria": {"catalogue": filters, "sort": "title_desc", "limit": 1},
    }
    response = await client.post(url, json=row, headers=admin_auth_headers)
    assert response.status_code in (200, 201), response.text
    for endpoint in ("homepage/rows", f"libraries/{library}/rows"):
        preview = (await get(endpoint))[0]
        assert preview["items"] == cards[:1]
        assert preview["browse"]["sort"] == "title_desc"
        assert all(preview["browse"]["catalogue"][key] == value for key, value in filters.items())
    db_session.add(UserItemState(user_id=test_user.id, item_id=cards[0]["id"], watched=True))
    await db_session.commit()
    assert (await get("homepage/rows"))[0]["items"] == cards[1:]
    assert (await get("homepage/rows", admin_auth_headers))[0]["items"][0]["title"] == "Écho"
    assert await get("items/alphabet", **params, **filters) == {"A": 1}
    filters["year_to"] = 1990
    assert (await client.post(url, json=row, headers=admin_auth_headers)).status_code == 400
    assert (await client.get("/api/v1/items", params=filters, headers=auth_headers)).status_code == 422


async def test_series_filter_uses_released_episodes(client, db_session, test_library, test_user, auth_headers):
    series = MediaItem(kind="series", metadata_library_id=test_library.id, title="Serie")
    db_session.add(series)
    await db_session.flush()
    episodes = [
        MediaItem(
            kind="episode", series_id=series.id, metadata_library_id=test_library.id, release_date=date(year, 1, 1)
        )
        for year in (2000, 2001, 2999)
    ]
    db_session.add_all(episodes)
    await db_session.flush()
    for index in range(2):
        db_session.add(UserItemState(user_id=test_user.id, item_id=episodes[index].id, watched=True))
        await db_session.commit()
        for watched in (True, False):
            response = await client.get(
                "/api/v1/items", params={"kind": "series", "watched": watched}, headers=auth_headers
            )
            assert response.status_code == 200
            assert len(response.json()) == int(watched == bool(index))
            assert all(card["watched"] == watched for card in response.json())


async def test_local_filter_choices_and_matches(client, db_session, test_library, auth_headers):
    other = Library(name="Other", path="/other", library_type="movie")
    db_session.add(other)
    await db_session.flush()
    for library, kind, name, year in [
        (test_library, "movie", "Élodie", 2021),
        (test_library, "movie", "Chris", 2019),
        (test_library, "series", "Hidden", 2025),
        (other, "movie", "Other", 1999),
    ]:
        db_session.add(
            MediaItem(
                kind=kind,
                metadata_library_id=library.id,
                title=name,
                provider_data={"year": year},
                genres=[{"name": "Drama"}],
                credits=[{"name": name, "group": "cast"}, {"name": "Anna", "group": "director"}],
            )
        )
    await attach_movie_files(db_session, test_library)
    await db_session.commit()
    params = {"library_id": test_library.id, "kind": "movie"}

    async def choices(field, **kwargs):
        response = await client.get(
            "/api/v1/items/filter-values", params={**params, "field": field, **kwargs}, headers=auth_headers
        )
        assert response.status_code == 200
        return response.json()

    assert await choices("actor") == ["Chris", "Élodie"]
    assert await choices("actor", q="elod") == ["Élodie"]
    assert await choices("actor", limit=1, skip=1) == ["Élodie"]
    assert await choices("director") == ["Anna"]
    assert await choices("genre") == ["Drama"]
    assert await choices("year") == ["2021", "2019"]
    assert await choices("decade") == ["2020", "2010"]
    response = await client.get(
        "/api/v1/items/alphabet", params={**params, "actor": "Élodie", "director": "Anna"}, headers=auth_headers
    )
    assert response.json() == {"E": 1}


async def test_duplicate_and_unmatched_presets(client, db_session, test_library, auth_headers):
    async def create(title, kind="movie", **values):
        item = MediaItem(title=title, kind=kind, metadata_library_id=test_library.id, **values)
        db_session.add(item)
        await db_session.flush()
        return item

    async def attach(item, filename):
        file = MediaFile(
            file_path=f"{test_library.path}/{filename}.mkv", file_name=filename, file_size=10, file_extension="mkv"
        )
        db_session.add(file)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))

    for title in ("First", "Second"):
        await attach(await create(title, provider_ids={"tmdb": "1"}), title)
    movie = await create("Versions")
    await attach(movie, "v1")
    await attach(movie, "v2")
    await attach(await create("Unknown", metadata_status="needs_identification"), "single")
    show = await create("Show", "series")
    episodes = [await create(str(n), "episode", series_id=show.id, episode_number=n + 1) for n in range(2)]
    for n, episode in enumerate(episodes):
        await attach(episode, f"episode{n}")
    await db_session.commit()

    async def titles(kind, preset):
        response = await client.get(
            "/api/v1/items",
            params={"library_id": test_library.id, "kind": kind, "preset": preset},
            headers=auth_headers,
        )
        assert response.status_code == 200
        return [entry["title"] for entry in response.json()]

    assert await titles("movie", "duplicates") == ["First", "Second", "Versions"]
    assert await titles("movie", "unmatched") == ["Unknown"]
    assert await titles("series", "duplicates") == []
    await attach(episodes[1], "extra")
    await db_session.commit()
    assert await titles("series", "duplicates") == ["Show"]


async def test_advanced_catalogue_group(client, db_session, test_library, test_user, auth_headers, admin_auth_headers):
    params = {"library_id": test_library.id, "kind": "movie"}
    for title, original, year in [("Écho", "Echo", 2020), ("Bravo", "Other", 1999), ("Charlie", "Third", 2023)]:
        item = MediaItem(
            title=title,
            original_title=original,
            kind="movie",
            metadata_library_id=test_library.id,
            release_date=date(year, 1, 1),
            created_at=datetime(2021, 2, 1),
            credits=[
                {"name": "Éric", "group": "cast"},
                {"name": title, "group": "cast"},
                {"name": "Echo", "group": "director"},
            ],
            genres=[{"name": "Action"}, {"name": "Drama"}],
        )
        db_session.add(item)
        await attach_movie_files(db_session, test_library)
        if year == 2020:
            db_session.add(ItemRating(user_id=test_user.id, item_id=item.id, stars=4, updated_at=datetime.now()))
    await db_session.commit()

    async def request(rules, mode="and", endpoint="", headers=auth_headers):
        return await client.get(
            "/api/v1/items" + endpoint,
            params={**params, "advanced": json.dumps({"mode": mode, "rules": rules})},
            headers=headers,
        )

    async def titles(*rules, mode="and", headers=auth_headers):
        response = await request(rules, mode, headers=headers)
        assert response.status_code == 200, response.text
        return sorted(card["title"] for card in response.json())

    same = {"field": "title", "op": "eq", "other": "original_title"}
    old = {"field": "year", "op": "lt", "value": 2000}
    assert await titles(same, old, mode="or") == ["Bravo", "Écho"]
    assert await titles(same, old) == []
    assert await titles({"field": "release_date", "op": "gt", "other": "added_date"}) == ["Charlie"]
    assert await titles({"field": "title", "op": "starts", "value": "EC"}) == ["Écho"]
    assert await titles({"field": "title", "op": "ends", "value": "vo"}) == ["Bravo"]
    assert await titles({"field": "title", "op": "contains", "value": "%"}) == []
    assert await titles({"field": "actor", "op": "excludes", "value": "eric"}) == []
    assert await titles({"field": "genre", "op": "ne", "value": "Drama"}) == []
    assert await titles({"field": "actor", "op": "eq", "other": "director"}) == ["Écho"]
    assert await titles({"field": "watched", "op": "eq", "value": False}, old) == ["Bravo"]
    rating = {"field": "rating", "op": "gte", "value": 4}
    assert await titles(rating) == ["Écho"]
    assert await titles(rating, headers=admin_auth_headers) == []
    assert (await request([same, old], "or", "/alphabet")).json() == {"B": 1, "E": 1}
    row = {
        "library_id": test_library.id,
        "name": "Custom",
        "visible_on_homepage": True,
        "filter_criteria": {"catalogue": {"advanced": {"mode": "or", "rules": [same, old]}}},
    }
    result = await client.post(
        f"/api/v1/dashboard/libraries/{test_library.id}/recommendation-rows", json=row, headers=admin_auth_headers
    )
    assert result.status_code in (200, 201), result.text
    rows = (await client.get("/api/v1/homepage/rows", headers=auth_headers)).json()
    assert [card["title"] for card in rows[0]["items"]] == ["Bravo", "Écho"]
    for bad in [
        {"field": "year", "op": "contains", "value": 2020},
        {"field": "year", "op": "eq", "other": "title"},
        {"field": "rating", "op": "gt", "value": True},
        {**same, "value": "Echo"},
        {"field": "title", "op": "gt", "value": "X"},
        {"field": "watched", "op": "starts", "value": True},
        {"field": "added_date", "op": "eq", "value": "2024-02-31"},
    ]:
        assert (await request([bad])).status_code == 422


async def test_random_catalogue_pagination_and_row_expansion(client, db_session, auth_headers, test_library):
    library = test_library.id
    db_session.add_all(MediaItem(kind="movie", metadata_library_id=library, title=f"Film {i}") for i in range(32))
    db_session.add(
        RecommendationRow(
            library_id=library,
            name="Surprise",
            visible_on_homepage=True,
            visible_on_recommend=True,
            filter_criteria={"catalogue": {}, "sort": "random", "limit": 5},
        )
    )
    await attach_movie_files(db_session, test_library)
    await db_session.commit()

    async def page(seed, skip=0, limit=32):
        response = await client.get(
            "/api/v1/items",
            headers=auth_headers,
            params={
                "library_id": library,
                "kind": "movie",
                "sort": "random",
                "seed": seed,
                "skip": skip,
                "limit": limit,
            },
        )
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()]

    order = await page(0)
    assert len(set(order)) == 32
    assert await page(0, 0, 12) + await page(0, 12, 20) == order
    assert await page(4294967295) != order
    for url in ("homepage/rows", f"libraries/{library}/rows"):

        async def preview(seed, url=url):
            response = await client.get("/api/v1/" + url, headers=auth_headers, params={"seed": seed})
            assert response.status_code == 200
            return response.json()[0]

        row = await preview(0)
        assert await preview(0) == row
        other = await preview(42)
        assert other["shuffle_seed"] != row["shuffle_seed"]
        assert other["items"] != row["items"]
        assert [card["id"] for card in row["items"]] == await page(row["shuffle_seed"], limit=5)


async def test_collection_placeholders_stay_out_of_library_and_rows(client, db_session, test_library, auth_headers):
    library = test_library.id
    saga = MediaItem(kind="collection", title="Saga", metadata_library_id=library)
    db_session.add(saga)
    await db_session.flush()

    def movie(title, year):
        return MediaItem(
            kind="movie",
            title=title,
            collection_id=saga.id,
            metadata_library_id=library,
            release_date=date(year, 1, 1),
            metadata_status="ready",
            genres=[{"name": title}],
        )

    db_session.add(movie("Local", 2022))
    await attach_movie_files(db_session, test_library)
    db_session.add_all([movie("Absent", 2009), movie("Upcoming", 2999)])
    db_session.add(
        RecommendationRow(
            library_id=library,
            name="Films",
            visible_on_homepage=True,
            visible_on_recommend=True,
            filter_criteria={"catalogue": {}, "sort": "title", "limit": 1},
        )
    )
    await db_session.commit()

    async def get(path, **params):
        response = await client.get("/api/v1/" + path, params=params, headers=auth_headers)
        assert response.status_code == 200, response.text
        return response.json()

    scope = {"library_id": library, "kind": "movie"}
    assert await get("items/genres", **scope) == ["Local"]
    assert await get("items/filter-values", **scope, field="year") == ["2022"]
    assert await get("items/alphabet", **scope, available_titles=True) == {"L": 1}
    cards = await get("items", **scope, available_titles=True, sort="title", limit=1)
    assert [card["title"] for card in cards] == ["Local"]
    for path in ("homepage/rows", f"libraries/{library}/rows"):
        assert [card["title"] for card in (await get(path))[0]["items"]] == ["Local"]
    members = await get("items", collection_id=saga.id)
    assert [card["availability"] for card in members] == ["missing", "available", "upcoming"]


async def test_track_filters_respect_visible_editions_and_group_episodes(
    client, db_session, test_library, auth_headers
):
    scope = {"library_id": test_library.id, "kind": "movie"}
    movie = MediaItem(kind="movie", title="Orbite", metadata_library_id=test_library.id)
    series = MediaItem(kind="series", title="Voyage", metadata_library_id=test_library.id)
    db_session.add_all([movie, series])
    await db_session.flush()
    episode = MediaItem(kind="episode", title="Départ", series_id=series.id, metadata_library_id=test_library.id)
    db_session.add(episode)
    await db_session.flush()
    for title, name, deleted in [(movie, "film", False), (movie, "old", True), (episode, "episode", False)]:
        file = MediaFile(
            file_path=f"{test_library.path}/{name}.mkv",
            file_name=name,
            file_size=10,
            file_extension="mkv",
            deleted_at=datetime(2026, 1, 1) if deleted else None,
        )
        db_session.add(file)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=title.id, media_file_id=file.id))
        db_session.add(
            VideoTrack(
                media_file_id=file.id, stream_index=0, codec="hevc", dv_profile=None if deleted else 8, hdr10_plus=True
            )
        )
        db_session.add(
            AudioTrack(
                media_file_id=file.id,
                stream_index=1,
                codec="dts" if deleted else "truehd",
                profile="DTS-HD MA + DTS:X" if deleted else "Dolby TrueHD + Dolby Atmos",
            )
        )
    await db_session.commit()

    async def get(path, **params):
        response = await client.get("/api/v1/items" + path, params={**scope, **params}, headers=auth_headers)
        assert response.status_code == 200, response.text
        return response.json()

    assert await get("/filter-values", field="technology") == ["Dolby Atmos", "Dolby Vision", "HDR10+"]
    assert await get("", technology="DTS:X") == []
    assert await get("/alphabet", technology="HDR10+") == {"O": 1}
    assert [i["id"] for i in await get("", technology="Dolby Atmos")] == [movie.id]
    scope["kind"] = "series"
    assert await get("/filter-values", field="technology", q="vision") == ["Dolby Vision"]
    assert [i["id"] for i in await get("", technology="Dolby Vision")] == [series.id]
