from datetime import date, datetime
from unittest.mock import AsyncMock

import pytest

from app.models import Artwork, MediaFile, MediaItem, MediaItemFile, MediaView
from app.models.watchlist import FollowedTitle, WatchlistEntry
from app.services.metadata.providers import TMDB
from app.services.metadata.types import ProviderUnavailable


@pytest.fixture
async def film(db_session, test_library):
    movie = MediaItem(
        kind="movie",
        title="Example",
        metadata_library_id=test_library.id,
        provider_ids={"tmdb": "42"},
        credits=[{"source": "tmdb", "id": 13, "name": "Ada", "group": "cast", "role": "Alex"}],
    )
    file = MediaFile(
        file_path=f"{test_library.path}/video.mkv",
        file_name="video.mkv",
        file_extension=".mkv",
        file_size=10,
        duration=120,
    )
    db_session.add_all([movie, file])
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=movie.id, media_file_id=file.id))
    await db_session.commit()
    return movie, file


async def test_rating_and_history(client, db_session, test_user, auth_headers, admin_auth_headers, film):
    movie, file = film
    url = f"/api/v1/profile/ratings/{movie.id}"
    feed = "/api/v1/profile/activity"
    db_session.add(
        MediaView(
            user_id=test_user.id, media_file_id=file.id, position_seconds=60, duration_seconds=120, resume_active=True
        )
    )
    await db_session.commit()
    assert (await client.get(feed)).status_code == 401
    for value in [0, 0.5, 4.5, 5.5, 6, 2.1, True]:
        assert (await client.put(url, headers=auth_headers, json={"stars": value})).status_code == 422
    for value in [1, 2, 3, 4, 5]:
        assert (await client.put(url, headers=auth_headers, json={"stars": value})).status_code == 200
    assert (await client.get(f"/api/v1/items/{movie.id}", headers=auth_headers)).json()["my_rating"] == 5
    assert (await client.get(feed, headers=admin_auth_headers)).json() == []
    rows = (await client.get(feed, headers=auth_headers)).json()
    assert {r["kind"]: r["stars"] for r in rows} == {"rating": 5, "partial": None}
    assert (await client.put(url, headers=auth_headers, json={"stars": None})).status_code == 200
    rows = (await client.get(feed, headers=auth_headers)).json()
    assert len(rows) == 1 and rows[0]["item"]["progress_percent"] == 50
    for value in [False, True, False]:
        response = await client.put(
            f"/api/v1/items/{movie.id}/watch-state", headers=auth_headers, json={"watched": value}
        )
        assert response.status_code == 200
        assert [r["kind"] for r in (await client.get(feed, headers=auth_headers)).json()] == (
            ["watched"] if value else []
        )


async def test_discovery_and_tastes(client, auth_headers, admin_auth_headers, monkeypatch, film):
    movie, _ = film
    cast = [
        {"media_type": "movie", "id": 42, "title": "Example", "character": "Alex", "release_date": "2000-01-01"},
        {
            "media_type": "tv",
            "id": 42,
            "name": "Remote",
            "first_air_date": "2020-03-01",
            "vote_average": 7.4,
            "vote_count": 58,
        },
    ]

    def get(path, **params):
        assert params["language"] == "fr"
        if path == "person/13":
            return {"name": "Ada", "combined_credits": {"cast": cast, "crew": [{**cast[0], "job": "Director"}]}}
        return {"results": [*cast, {"media_type": "person", "id": 13, "name": "Ada"}]}

    monkeypatch.setattr(TMDB, "get", AsyncMock(side_effect=get))
    person = (await client.get("/api/v1/people/13?language=fr", headers=auth_headers)).json()
    assert [card["id"] for card in person["available"]] == [movie.id]
    works = {w["key"]: w for w in person["works"]}
    assert works["tmdb:movie:42"]["roles"] == ["Alex", "Director"]
    assert works["tmdb:movie:42"]["credits"] == {"cast": ["Alex"], "crew": ["Director"]}
    assert works["tmdb:series:42"]["credits"] == {"cast": []}
    assert works["tmdb:series:42"]["item_id"] is None
    assert works["tmdb:series:42"]["tmdb_score"] == pytest.approx(7.4)
    results = (await client.get("/api/v1/profile/search?q=Example&language=fr", headers=auth_headers)).json()
    assert len(results["titles"]) == 2
    url = "/api/v1/profile/tastes"
    body = {"titles": results["titles"], "revision": 0}
    assert (await client.put(url, headers=auth_headers, json=body)).status_code == 200
    assert (await client.put(url, headers=auth_headers, json=body)).status_code == 409
    assert (await client.get(url, headers=admin_auth_headers)).json()["titles"] == []
    assert (await client.get(url, headers=auth_headers)).json()["titles"] == results["titles"]
    assert (await client.get("/api/v1/profile/activity", headers=auth_headers)).json() == []
    assert (await client.put(url, headers=auth_headers, json={"titles": [], "revision": 1})).status_code == 200

    monkeypatch.setattr(TMDB, "get", AsyncMock(side_effect=ProviderUnavailable("offline")))
    person = (await client.get("/api/v1/people/13", headers=auth_headers)).json()
    assert person["offline"] and person["name"] == "Ada" and person["available"][0]["id"] == movie.id
    assert person["known_for_department"] is None

    assert person["works"][0]["credits"] == {"cast": ["Alex"]}


async def test_person_crew_and_local_cast(client, auth_headers, monkeypatch, film):
    movie, _ = film
    row = {"media_type": "movie", "id": 42, "title": "Example"}
    crew: list[dict[str, str | float]] = [
        {**row, "job": job}
        for job in ("Writer", "Producer", "Producer", "Executive Producer", "Director of Photography")
    ]
    crew.append({"media_type": "tv", "id": 42, "name": "Other", "job": "Director", "vote_average": 8.3})
    monkeypatch.setattr(TMDB, "get", AsyncMock(return_value={"name": "Ada", "combined_credits": {"crew": crew}}))
    person = (await client.get("/api/v1/people/13", headers=auth_headers)).json()
    works = {w["key"]: w for w in person["works"]}
    assert works["tmdb:movie:42"]["item_id"] == movie.id
    assert works["tmdb:movie:42"]["credits"] == {
        "cast": ["Alex"],
        "crew": ["Writer", "Producer", "Executive Producer", "Director of Photography"],
    }
    assert works["tmdb:series:42"]["credits"] == {"crew": ["Director"]}
    assert works["tmdb:series:42"]["tmdb_score"] == pytest.approx(8.3)


async def test_clearing_one_episode_keeps_the_next_resume(client, db_session, film, auth_headers, test_user):
    first, file = film
    first.kind = "episode"
    second = MediaItem(kind="episode", title="Next", metadata_library_id=first.metadata_library_id)
    db_session.add(second)
    await db_session.flush()
    link = await db_session.get(MediaItemFile, (first.id, file.id))
    link.start_seconds, link.end_seconds = 0, 60
    db_session.add(MediaItemFile(item_id=second.id, media_file_id=file.id, start_seconds=60, end_seconds=120))
    await db_session.commit()
    url = f"/api/v1/items/{first.id}/watch-state"
    assert (await client.put(url, headers=auth_headers, json={"watched": True})).status_code == 200
    db_session.add(
        MediaView(
            user_id=test_user.id, media_file_id=file.id, position_seconds=90, duration_seconds=120, resume_active=True
        )
    )
    await db_session.commit()
    feed = "/api/v1/profile/activity"
    rows = (await client.get(feed, headers=auth_headers)).json()
    assert {row["item"]["id"]: row["kind"] for row in rows} == {first.id: "watched", second.id: "partial"}
    assert (await client.put(url, headers=auth_headers, json={"watched": False})).status_code == 200
    remaining = (await client.get(feed, headers=auth_headers)).json()
    assert [(row["item"]["id"], row["item"]["progress_percent"]) for row in remaining] == [(second.id, 50)]


async def test_paginated_trends_only_offer_released_movies_and_series(client, auth_headers, monkeypatch, film):
    from datetime import UTC, datetime, timedelta

    today = datetime.now(UTC).date()
    tomorrow = (today + timedelta(days=1)).isoformat()
    movie = {"media_type": "movie", "title": "Film", "id": 11, "release_date": today.isoformat()}
    series = {"media_type": "tv", "name": "Show", "id": 11, "first_air_date": "2020-01-01"}
    get = AsyncMock(
        return_value={
            "total_pages": 2,
            "results": [
                movie,
                series,
                series,
                {**movie, "id": 2, "release_date": tomorrow},
                {**series, "id": 3, "first_air_date": tomorrow},
                {**movie, "id": 4, "release_date": ""},
                {**series, "id": 5, "first_air_date": "missing"},
                {**movie, "id": 6, "adult": True},
                {"media_type": "person", "name": "Test", "id": 8},
            ],
        }
    )
    monkeypatch.setattr(TMDB, "get", get)
    path = "/api/v1/profile/search"
    page = (await client.get(path, headers=auth_headers)).json()
    get.assert_awaited_once_with("trending/all/day", language="en", page=1)
    assert page["has_more"]
    assert [t["key"] for t in page["titles"]] == ["tmdb:movie:11", "tmdb:series:11"]
    page2 = (await client.get(path + "?page=2&language=fr", headers=auth_headers)).json()
    get.assert_awaited_with("trending/all/day", language="fr", page=2)
    assert not page2["has_more"]
    assert (await client.get(path + "?q=Example", headers=auth_headers)).json()["titles"] == page["titles"]
    assert (await client.get(path + "?page=501", headers=auth_headers)).status_code == 422


@pytest.mark.parametrize(("kind", "endpoint"), [("movie", "movie"), ("series", "tv")])
async def test_filter_applies_before_pagination(client, auth_headers, db_session, film, monkeypatch, kind, endpoint):
    from datetime import date

    movie, _ = film
    movie.release_date = date(2000, 1, 1)
    await db_session.commit()
    result = (
        {"id": 123, "name": "Show", "first_air_date": "2020-04-04"}
        if kind == "series"
        else {"id": 123, "title": "Film", "release_date": "2020-04-04"}
    )
    get = AsyncMock(return_value={"results": [result], "total_pages": 3})
    monkeypatch.setattr(TMDB, "get", get)
    path = f"/api/v1/profile/search?kind={kind}"
    page = (await client.get(path + "&page=2", headers=auth_headers)).json()
    get.assert_awaited_once_with(f"trending/{endpoint}/day", language="en", page=2)
    assert page["has_more"]
    assert [t["key"] for t in page["titles"]] == [f"tmdb:{kind}:123"]
    matches = (await client.get(path + "&q=Example", headers=auth_headers)).json()
    get.assert_awaited_with(f"search/{endpoint}", language="en", page=1, query="Example", include_adult="false")
    assert [t["key"] for t in matches["titles"]] == (
        ["tmdb:movie:42", "tmdb:movie:123"] if kind == "movie" else ["tmdb:series:123"]
    )


@pytest.mark.parametrize("kind", ["movie", "series"])
async def test_high_ratings_and_explicit_favorites(client, db_session, film, auth_headers, admin_auth_headers, kind):
    item, _ = film
    item.kind = kind
    db_session.add(Artwork(item_id=item.id, role="poster", path="poster.jpg", sha256="abc", source="tmdb"))
    await db_session.commit()
    url = "/api/v1/profile/tastes"
    rating = f"/api/v1/profile/ratings/{item.id}"
    manual = {"key": f"tmdb:{kind}:42", "title": "Example", "year": None, "poster": None}

    async def rate(value):
        assert (await client.put(rating, headers=auth_headers, json={"stars": value})).status_code == 200
        return (await client.get(url, headers=auth_headers)).json()

    async def edit(previous, titles):
        result = await client.put(url, headers=auth_headers, json={**previous, "titles": titles})
        assert result.status_code == 200
        return result.json()

    low = await rate(4)
    assert low["titles"] == []
    high = await rate(5)
    assert high["titles"] == [{**manual, "poster": f"/api/v1/items/{item.id}/images/poster?v=abc"}]
    assert (await client.get(url, headers=admin_auth_headers)).json()["titles"] == []
    assert (await client.put(url, headers=auth_headers, json=low)).status_code == 409
    await edit(high, high["titles"])
    assert (await rate(4))["titles"] == []
    high = await rate(5)
    assert (await edit(high, []))["titles"] == []
    assert (await client.get(f"/api/v1/items/{item.id}", headers=auth_headers)).json()["my_rating"] == 5
    await rate(5)
    low = await rate(None)
    assert low["titles"] == []
    await edit(low, [manual])
    assert len((await rate(5))["titles"]) == 1
    assert (await rate(3))["titles"] == [manual]
    assert (await rate(None))["titles"] == [manual]


async def test_more_than_250_favorites(client, auth_headers):
    titles = [{"key": f"tmdb:movie:{n}", "title": str(n)} for n in range(1, 302)]
    result = await client.put("/api/v1/profile/tastes", headers=auth_headers, json={"revision": 0, "titles": titles})
    assert result.status_code == 200
    assert len(result.json()["titles"]) == 301


@pytest.mark.parametrize(("kind", "endpoint"), [("movie", "movie"), ("series", "tv")])
async def test_remote_detail(client, auth_headers, monkeypatch, kind, endpoint):
    url = f"/api/v1/discovery/{kind}/42?language=fr-FR"
    get = AsyncMock(
        return_value={
            "id": 42,
            "title" if kind == "movie" else "name": "Exemple",
            "translations": {
                "translations": [
                    {
                        "iso_639_1": "fr",
                        "iso_3166_1": "CA",
                        "data": {"title": "Titre canadien", "name": "Titre canadien"},
                    }
                ]
            },
            "runtime": 123,
            "status": "Ended",
            "videos": {"results": [{"type": "Trailer", "site": "YouTube", "key": "abcdefghijk", "iso_639_1": "fr"}]},
            "release_date" if kind == "movie" else "first_air_date": "2021-01-02",
            "poster_path": "/poster.jpg",
            "vote_average": 8,
            "vote_count": 12,
            "credits": {"cast": [{"id": 13, "name": "Ada", "character": "Alex", "profile_path": "/ada.jpg"}]},
            "content_ratings": {"results": [{"iso_3166_1": "FR", "rating": "12"}]},
        }
    )
    monkeypatch.setattr(TMDB, "get", get)
    assert (await client.get(url)).status_code == 401
    result = (await client.get(url, headers=auth_headers)).json()
    get.assert_awaited_once()
    assert get.await_args is not None
    assert get.await_args.args == (f"{endpoint}/42",)
    assert get.await_args.kwargs["language"] == "fr-FR"
    assert result["title"] == "Exemple" and result["year"] == 2021
    assert result["series_status"] == ("ended" if kind == "series" else None)
    assert result["duration_seconds"] == (7380 if kind == "movie" else None)
    assert result["credits"][0]["role"] == "Alex"
    assert result["trailer"]["url"] == "https://www.youtube.com/watch?v=abcdefghijk"
    assert result["tmdb_score"] == 8
    if kind == "series":
        assert result["age_rating"] == "12"
    get.return_value = {"id": 42, "adult": True}
    assert (await client.get(url, headers=auth_headers)).status_code == 404
    get.side_effect = ProviderUnavailable("offline")
    assert (await client.get(url, headers=auth_headers)).status_code == 503


@pytest.mark.parametrize("kind", ["movie", "series"])
async def test_followed_title_arrival(
    client, auth_headers, admin_auth_headers, monkeypatch, db_session, film, test_library, kind
):
    movie, _ = film
    url = "/api/v1/users/me/followed"
    target = f"{url}/{kind}/51"
    get = AsyncMock(return_value={"id": 51, "title": "Title", "name": "Title"})
    monkeypatch.setattr(TMDB, "get", get)
    assert (await client.get(url)).status_code == 401
    for _ in range(2):
        assert (await client.put(target, headers=auth_headers)).json() is True
    assert (await client.get(f"/api/v1/discovery/{kind}/51", headers=auth_headers)).json()["in_watchlist"]
    assert not (await client.get(url, headers=admin_auth_headers)).json()["titles"]
    get.side_effect = ProviderUnavailable("offline")
    other = MediaItem(
        kind="series" if kind == "movie" else "movie",
        title="Other",
        metadata_library_id=test_library.id,
        provider_ids={"tmdb": "51"},
    )
    db_session.add(other)
    await db_session.commit()
    home = url + "?available_only=true&limit=1"
    assert not (await client.get(home, headers=auth_headers)).json()["titles"]
    pending = (await client.get(url, headers=auth_headers)).json()
    assert len(pending["titles"]) == 1 and pending["titles"][0]["item_id"] is None
    assert pending["titles"][0]["item"] is None
    if kind == "series":
        show = MediaItem(kind="series", title="Title", metadata_library_id=test_library.id, provider_ids={"tmdb": "51"})
        db_session.add(show)
        await db_session.flush()
        movie.kind = "episode"
        movie.series_id = show.id
        local_id = show.id
    else:
        movie.provider_ids = {"tmdb": "51"}
        local_id = movie.id
    await db_session.commit()
    ready = (await client.get(url, headers=auth_headers)).json()
    assert ready["arrivals"] == 1 and ready["titles"][0]["new_arrival"]
    assert ready["titles"][0]["item_id"] == local_id
    card = ready["titles"][0]["item"]
    assert card["id"] == local_id and card["kind"] == kind and card["availability"] == "available"
    if kind == "movie":
        assert card["playable_file_id"] == film[1].id
    assert (await client.get(home, headers=auth_headers)).json() == ready
    local = (await client.get(f"/api/v1/items/{local_id}", headers=auth_headers)).json()
    assert local["in_watchlist"] and local["followed_tmdb_id"] == 51
    assert (await client.get(url + "?limit=0", headers=auth_headers)).json()["arrivals"] == 1
    test_library.enabled = False
    await db_session.commit()
    assert (await client.get(url, headers=auth_headers)).json()["arrivals"] == 0
    assert not (await client.get(home, headers=auth_headers)).json()["titles"]
    test_library.enabled = True
    await db_session.commit()
    await client.put(target + "/seen", headers=admin_auth_headers)
    assert (await client.get(url, headers=auth_headers)).json()["arrivals"] == 1
    await client.put(target + "/seen", headers=auth_headers)
    assert (await client.get(url, headers=auth_headers)).json()["arrivals"] == 0
    assert (await client.get(home, headers=auth_headers)).json()["titles"][0]["item_id"] == local_id
    assert (await client.delete(target, headers=auth_headers)).json() is False
    assert not (await client.get(url, headers=auth_headers)).json()["titles"]


async def test_person_filters_nonfiction_but_retains_available_credits(client, auth_headers, monkeypatch, film):
    movie, _ = film
    cast = [
        {"media_type": "movie", "id": 42, "title": "Local", "genre_ids": [99, 878], "character": "Alex"},
        {"media_type": "movie", "id": 43, "title": "Documentary", "genre_ids": [99]},
        {"media_type": "tv", "id": 44, "name": "Talk", "genre_ids": [35, 10767]},
        {"media_type": "tv", "id": 45, "name": "Reality", "genre_ids": [10764]},
        {"media_type": "tv", "id": 42, "name": "Animation", "genre_ids": [16]},
        {"media_type": "movie", "id": 46, "title": "TV movie", "genre_ids": [10770]},
        {"media_type": "movie", "id": 47, "title": "Short"},
    ]
    crew = [
        {"media_type": "tv", "id": 48, "name": "News", "genre_ids": [10763], "job": "Producer"},
        {"media_type": "movie", "id": 43, "title": "Documentary", "job": "Director"},
        {"media_type": "movie", "id": 42, "title": "Local", "job": "Director"},
    ]
    get = AsyncMock(return_value={"name": "Ada", "combined_credits": {"cast": cast, "crew": crew}})
    monkeypatch.setattr(TMDB, "get", get)
    person = (await client.get("/api/v1/people/13", headers=auth_headers)).json()
    get.assert_awaited_once()
    assert [card["id"] for card in person["available"]] == [movie.id]
    assert {w["title"] for w in person["works"] if not w["available_only"]} == {"Animation", "TV movie", "Short"}
    (local,) = [w for w in person["works"] if w["available_only"]]
    assert local["item_id"] == movie.id
    assert local["credits"] == {"cast": ["Alex"], "crew": ["Director"]}


async def test_discovery_search(client, auth_headers, monkeypatch, film):
    get = AsyncMock(
        return_value={
            "total_pages": 4,
            "results": [
                {"media_type": "movie", "title": "Already here", "id": 42},
                {"media_type": "tv", "name": "Series", "id": 42, "first_air_date": "2021-01-01", "vote_average": 8.1},
                {"media_type": "movie", "title": "Remote", "id": 7, "poster_path": "/film.jpg"},
                {"media_type": "person", "name": "Ada", "id": 13, "profile_path": "/ada.jpg"},
                {"media_type": "person", "name": "Hidden", "id": 14, "adult": True},
                *[
                    {"media_type": "movie", "title": "Excluded", "id": genre, "genre_ids": [genre]}
                    for genre in (99, 10763, 10764, 10767)
                ],
            ],
        }
    )
    monkeypatch.setattr(TMDB, "get", get)
    url = "/api/v1/discovery/search?q=Example&language=fr&page=2"
    assert (await client.get(url)).status_code == 401
    results = (await client.get(url, headers=auth_headers)).json()
    get.assert_awaited_once_with("search/multi", query="Example", language="fr", page=2, include_adult="false")
    assert results["has_more"]
    hits = results["results"]
    assert [hit["kind"] for hit in hits] == ["series", "movie", "person"]
    assert hits[0]["year"] == 2021
    assert hits[0]["tmdb_score"] == pytest.approx(8.1)
    assert hits[2] == {"kind": "person", "name": "Ada", "id": 13, "portrait": "https://image.tmdb.org/t/p/w342/ada.jpg"}
    get.side_effect = ProviderUnavailable("offline")
    assert (await client.get(url, headers=auth_headers)).json()["offline"]


async def test_quick_search_requires_a_playable_title(client, auth_headers, db_session, film, test_library):
    movie, file = film
    series = MediaItem(kind="series", title="Example show", metadata_library_id=test_library.id)
    missing = MediaItem(kind="movie", title="Ex", metadata_library_id=test_library.id)
    db_session.add_all([series, missing])
    await db_session.flush()
    episode = MediaItem(
        kind="episode", title="Example episode", metadata_library_id=test_library.id, series_id=series.id
    )
    db_session.add(episode)
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=episode.id, media_file_id=file.id))
    await db_session.commit()
    url = "/api/v1/items?q=Ex&available_titles=true&limit=2"
    assert [item["id"] for item in (await client.get(url, headers=auth_headers)).json()] == [movie.id, series.id]


@pytest.mark.parametrize(("code", "gender"), [(1, "female"), (2, "male"), (3, "nonbinary"), (0, None), (99, None)])
async def test_person_department_comes_only_from_tmdb(client, auth_headers, monkeypatch, code, gender):
    crew = [{"media_type": "movie", "id": i, "title": f"Film {i}", "job": "Director"} for i in range(1, 6)]
    data = {"name": "Ada", "gender": code, "known_for_department": "Acting", "combined_credits": {"crew": crew}}
    get = AsyncMock(return_value=data)
    monkeypatch.setattr(TMDB, "get", get)
    person = (await client.get("/api/v1/people/13", headers=auth_headers)).json()
    assert person["known_for_department"] == "Acting"
    assert person["gender"] == gender
    get.assert_awaited_once()
    del data["known_for_department"]
    person = (await client.get("/api/v1/people/13", headers=auth_headers)).json()
    assert person["known_for_department"] is None


async def test_series_status_batch(client, auth_headers, monkeypatch):
    from datetime import UTC, datetime

    def lookup(path):
        if path == "tv/1":
            raise ProviderUnavailable("offline")
        return {
            "id": int(path.split("/")[1]),
            "adult": path == "tv/3",
            "status": "Returning Series",
            "next_episode_to_air": {"air_date": datetime.now(UTC).date().isoformat()},
        }

    get = AsyncMock(side_effect=lookup)
    monkeypatch.setattr(TMDB, "get", get)
    url = "/api/v1/discovery/series-status"
    assert (await client.get(url + "?ids=1")).status_code == 401
    for ids in [[0], list(range(1, 10))]:
        assert (await client.get(url, params={"ids": ids}, headers=auth_headers)).status_code == 422
    result = await client.get(url, params={"ids": [1, 2, 2, 3]}, headers=auth_headers)
    assert result.json() == {"2": "airing"}
    assert get.await_count == 3


async def test_watchlist_sort_before_paging(client, db_session, film, auth_headers, admin_auth_headers, test_user):
    movie, file = film
    movie.release_date = date(2027, 5, 1)
    db_session.add(WatchlistEntry(user_id=test_user.id, media_file_id=file.id, created_at=datetime(2026, 1, 1)))
    for key, title, month in [(42, "Available", 3), (43, "Bravo", 8), (44, "Alpha", 6), (45, "Unknown", None)]:
        db_session.add(
            FollowedTitle(
                user_id=test_user.id,
                kind="movie",
                tmdb_id=key,
                title=title,
                created_at=datetime(2026, 1, key - 40),
                release_date=date(2027, month, 1) if month else None,
            )
        )
    await db_session.commit()
    url = "/api/v1/users/me/watchlist-page"
    assert (await client.get(url)).status_code == 401
    assert (await client.get(url + "?sort=bad", headers=auth_headers)).status_code == 422
    assert (await client.get(url, headers=admin_auth_headers)).json() == {
        "available": [],
        "unavailable": [],
        "has_more": False,
    }

    async def page(**params):
        response = await client.get(url, headers=auth_headers, params=params)
        assert response.status_code == 200
        return response.json()

    first = await page(limit=1)
    assert first["has_more"]
    assert first["available"][0]["card"]["item"]["id"] == movie.id
    assert first["unavailable"][0]["card"]["title"] == "Unknown"
    second = await page(limit=1, skip=1)
    assert second["available"][0]["card"]["id"] == file.id
    assert second["unavailable"][0]["card"]["title"] == "Alpha"
    by_date = await page(sort="release_asc")
    assert [row["release_date"] for row in by_date["unavailable"]] == ["2027-06-01", "2027-08-01", None]
    assert (await page(sort="release"))["unavailable"][-1]["release_date"] is None
    assert (await page(sort="title_desc"))["unavailable"][0]["card"]["title"] == "Unknown"
    assert (await page(sort="added_asc"))["available"][0]["card"]["id"] == file.id
