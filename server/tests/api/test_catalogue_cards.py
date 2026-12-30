"""Catalogue query counts and pagination behavior with realistic user progress."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Library, MediaCardSchema, MediaFile, MediaItem, MediaItemFile, MediaView, RecommendationRow, User
from app.routers.v1.media import get_continue_watching_media_files, get_homepage_rows
from app.services.item_discovery import attach_file


async def seed_media(session: AsyncSession, count: int) -> list[MediaFile]:
    files = [
        MediaFile(
            file_path=f"/test/media/path/{index}.mp4",
            file_name=f"Film {index}",
            file_extension=".mp4",
            file_size=1000,
            duration=1000,
        )
        for index in range(count)
    ]
    session.add_all(files)
    await session.commit()
    return files


async def test_homepage_batches_rows_and_current_user_progress(
    db_session: AsyncSession,
    test_library: Library,
    test_user: User,
    admin_user: User,
) -> None:
    files = await seed_media(db_session, 30)
    db_session.add_all([
        RecommendationRow(
            library_id=test_library.id,
            name=f"Row {index}",
            visible_on_homepage=True,
            filter_criteria={"order_by": "duration", "order": "DESC", "limit": 3, "offset": index},
        )
        for index in range(10)
    ])
    db_session.add_all([
        MediaView(user_id=test_user.id, media_file_id=files[0].id, position_seconds=100),
        MediaView(user_id=admin_user.id, media_file_id=files[1].id, position_seconds=200),
    ])
    await db_session.commit()
    statements: list[str] = []
    engine = db_session.bind
    assert engine is not None

    def record(_connection, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        rows = await get_homepage_rows(test_user, db_session)
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
    assert len(statements) == 3  # Rows, batched file cards, then one batched editorial projection.
    assert len(rows) == 10
    assert [card.id for card in rows[0].items] == [file.id for file in files[:3]]
    assert isinstance(rows[0].items[0], MediaCardSchema)
    assert isinstance(rows[0].items[1], MediaCardSchema)
    assert rows[0].items[0].user_view is not None
    assert rows[0].items[0].user_view.position_seconds == 100
    assert rows[0].items[1].user_view is None
    assert not any("audio_track" in sql or "subtitle_track" in sql or "video_track" in sql for sql in statements)
    assert "file_path" not in rows[0].items[0].model_dump()
    assert "scan_error" not in rows[0].items[0].model_dump()


async def test_recommendation_rows_have_default_and_maximum_limits(
    db_session: AsyncSession,
    test_library: Library,
    test_user: User,
) -> None:
    await seed_media(db_session, 140)
    db_session.add_all([
        RecommendationRow(library_id=test_library.id, name="default", visible_on_homepage=True, filter_criteria={}),
        RecommendationRow(
            library_id=test_library.id, name="maximum", visible_on_homepage=True, filter_criteria={"limit": 10000}
        ),
    ])
    await db_session.commit()
    rows = await get_homepage_rows(test_user, db_session)
    assert [len(row.items) for row in rows] == [24, 100]


async def test_continue_watching_filters_completion_before_limit(
    db_session: AsyncSession,
    test_user: User,
    test_library: Library,
) -> None:
    files = await seed_media(db_session, 10)
    now = datetime.now(UTC).replace(tzinfo=None)
    db_session.add_all([
        MediaView(
            user_id=test_user.id,
            media_file_id=file.id,
            position_seconds=950 if index < 9 else 100,
            watched=index < 9,
            resume_active=index == 9,
            last_viewed_at=now - timedelta(minutes=index),
        )
        for index, file in enumerate(files)
    ])
    await db_session.commit()
    cards = await get_continue_watching_media_files(test_user, db_session, limit=1)
    assert [card.id for card in cards] == [files[-1].id]


async def test_keyset_page_survives_deletion_before_cursor(
    client: AsyncClient,
    db_session: AsyncSession,
    test_user: User,
    auth_headers: dict[str, str],
) -> None:
    files = await seed_media(db_session, 5)
    response = await client.get("/api/v1/media-files?limit=2", headers=auth_headers)
    assert response.status_code == 200
    first = response.json()
    assert [item["id"] for item in first] == [file.id for file in files[:2]]
    await db_session.delete(files[0])
    await db_session.commit()
    response = await client.get(f"/api/v1/media-files?limit=2&after_id={first[-1]['id']}", headers=auth_headers)
    assert [item["id"] for item in response.json()] == [file.id for file in files[2:4]]


@pytest.mark.parametrize("params", ["limit=0", "limit=101", "skip=-1", "after_id=-1", "skip=1&after_id=2"])
async def test_catalogue_rejects_unbounded_or_ambiguous_pages(
    client: AsyncClient,
    test_user: User,
    auth_headers: dict[str, str],
    params: str,
) -> None:
    assert (await client.get(f"/api/v1/media-files?{params}", headers=auth_headers)).status_code == 422


@pytest.mark.parametrize("library_type", ["movie", "tv_show"])
async def test_recent_releases_use_the_title_date_in_shelf_and_grid(
    library_type, db_session, test_library, client, auth_headers
):
    test_library.library_type = library_type
    db_session.add(
        RecommendationRow(
            library_id=test_library.id,
            name="Recently Released in %LIBRARY_NAME%",
            visible_on_recommend=True,
            is_special=True,
            filter_criteria={"catalogue": {"available_titles": True}, "sort": "release", "limit": 20},
        )
    )
    today = datetime.now(UTC).date()
    ids = []
    for index, file in enumerate(await seed_media(db_session, 4)):
        if library_type == "tv_show":
            name = f"Series {index} - S01E01 - Pilot.mkv"
            file.file_path = f"{test_library.path}/Series {index}/Season 01/{name}"
            file.file_name = name
        (item,) = await attach_file(db_session, file, [test_library])
        if item.kind == "episode":
            item.release_date = today
            item = await db_session.get(MediaItem, item.series_id)
        item.release_date = [today - timedelta(days=20), today, None, today + timedelta(days=1)][index]
        ids.append(item.id)
    await db_session.commit()
    response = await client.get(f"/api/v1/libraries/{test_library.id}/rows", headers=auth_headers)
    (row,) = response.json()
    assert [card["id"] for card in row["items"]] == [ids[1], ids[0]]
    spec = row["browse"]
    params = {
        "library_id": test_library.id,
        "kind": "movie" if library_type == "movie" else "series",
        "available_titles": spec["catalogue"]["available_titles"],
        "sort": spec["sort"],
        "advanced": json.dumps(spec["catalogue"]["advanced"]),
    }
    grid = await client.get("/api/v1/items", params=params, headers=auth_headers)
    assert [card["id"] for card in grid.json()] == [ids[1], ids[0]]


async def test_recent_tv_groups_local_episodes_before_pagination(db_session, test_library, client, auth_headers):
    test_library.library_type = "tv_show"
    db_session.add(
        RecommendationRow(
            library_id=test_library.id,
            name="Recently Added",
            visible_on_homepage=True,
            visible_on_recommend=True,
            is_special=True,
            filter_criteria={"order_by": "scanned_at", "order": "DESC", "limit": 2},
        )
    )
    for index, (title, season, episode) in enumerate([
        ("Other", 1, 1),
        ("Happy!", 1, 1),
        ("Happy!", 1, 2),
        ("Happy!", 2, 1),
    ]):
        name = f"{title} - S{season:02d}E{episode:02d} - Example.mkv"
        file = MediaFile(
            file_path=f"{test_library.path}/{title}/Season {season:02d}/{name}",
            file_name=name,
            file_size=1,
            file_extension=".mkv",
            scanned_at=datetime(2026, 1, 1) - timedelta(days=index),
            created_at=datetime(2026, 1, 1) + timedelta(days=index),
        )
        db_session.add(file)
        await db_session.flush()
        (child,) = await attach_file(db_session, file, [test_library])
        assert child.kind == "episode"
    await db_session.commit()
    for path in ["homepage/rows", f"libraries/{test_library.id}/rows"]:
        response = await client.get(f"/api/v1/{path}", headers=auth_headers)
        assert response.status_code == 200
        spec = response.json()[0]["browse"]
        assert spec["catalogue"]["available_titles"] and spec["sort"] == "added"
        cards = response.json()[0]["items"]
        params = {"library_id": test_library.id, "kind": "series", "available_titles": True, "sort": "added"}
        grid = (await client.get("/api/v1/items", params=params, headers=auth_headers)).json()
        assert [card["id"] for card in grid] == [card["id"] for card in cards]
        assert [card["sort_value"][:10] for card in grid] == ["2026-01-04", "2026-01-01"]
        assert [(card["kind"], card["title"], card["availability"]) for card in cards] == [
            ("series", "Happy!", "available"),
            ("series", "Other", "available"),
        ]
        seasons = (await client.get(f"/api/v1/items?parent_id={cards[0]['id']}", headers=auth_headers)).json()
        assert [card["season_number"] for card in seasons] == [1, 2]


async def test_expand_legacy_row_keeps_order_and_filters_beyond_preview(client, auth_headers, db_session, test_library):
    files = await seed_media(db_session, 3)
    ids = []
    for index, file in enumerate(files):
        file.duration = 100 + index
        (movie,) = await attach_file(db_session, file, [test_library])
        ids.append(movie.id)
    row = RecommendationRow(
        library_id=test_library.id,
        name="Long",
        visible_on_homepage=True,
        filter_criteria={
            "order_by": "duration",
            "order": "DESC",
            "limit": 1,
            "where": [{"field": "duration", "operator": "gt", "value": 100}],
        },
    )
    db_session.add(row)
    await db_session.commit()
    params = {"library_id": test_library.id, "kind": "movie", "row_id": row.id}

    async def get(path, **extra):
        return await client.get("/api/v1/items" + path, headers=auth_headers, params={**params, **extra})

    assert sum((await get("/alphabet")).json().values()) == 2
    assert [card["id"] for card in (await get("", sort="row")).json()] == ids[:0:-1]
    assert [card["id"] for card in (await get("", sort="row_reverse")).json()] == ids[1:]
    assert (await get("", library_id=test_library.id + 1)).status_code == 404
    row.visible_on_homepage = False
    await db_session.commit()
    assert (await get("/alphabet")).status_code == 404


async def test_card_sort_values_use_visible_files(client, auth_headers, db_session, test_library):
    files = await seed_media(db_session, 4)
    for file, bitrate in zip(files, [5_000_000, 41_200_000, None, 90_000_000], strict=True):
        file.bitrate = bitrate
        await attach_file(db_session, file, [test_library])
    files[-1].deleted_at = datetime.now(UTC)
    await db_session.commit()

    async def values(sort):
        response = await client.get(
            "/api/v1/items", params={"library_id": test_library.id, "kind": "movie", "sort": sort}, headers=auth_headers
        )
        assert response.status_code == 200, response.text
        return [card["sort_value"] for card in response.json()]

    assert await values("bitrate") == [41_200_000, 5_000_000, None, None]
    assert await values("bitrate_asc") == [5_000_000, 41_200_000, None, None]
    assert await values("title") == [None] * 4


async def test_resolution_duration_and_score_order(client, auth_headers, db_session, test_library, test_user):
    files = await seed_media(db_session, 7)
    dimensions = [(3840, 1600), (1920, 800), (1280, 534), (720, 480), (640, 360), (None, None), (7680, 4320)]
    movies = []
    for index, (file, (width, height)) in enumerate(zip(files, dimensions, strict=True)):
        file.width, file.height = width, height
        file.duration = (index + 1) * 100
        if index == 6:
            db_session.add(MediaItemFile(media_file_id=file.id, item_id=movies[0].id))
            continue
        movie = MediaItem(
            kind="movie",
            title=str(index),
            metadata_library_id=test_library.id,
            provider_ids={"tmdb": "1"},
            provider_data={"tmdb_score": {"tmdb": "2" if index == 5 else "1", "value": index + 1}},
        )
        db_session.add(movie)
        await db_session.flush()
        db_session.add(MediaItemFile(media_file_id=file.id, item_id=movie.id))
        movies.append(movie)
    await db_session.commit()

    async def cards(sort):
        result = await client.get(
            "/api/v1/items", params={"sort": sort, "kind": "movie", "library_id": test_library.id}, headers=auth_headers
        )
        assert result.status_code == 200, result.text
        return result.json()

    assert [c["sort_value"] for c in await cards("resolution")] == [4320, 1080, 720, 480, 360, None]
    db_session.add(
        MediaView(user_id=test_user.id, media_file_id=files[-1].id, resume_active=True, duration_seconds=750)
    )
    await db_session.commit()
    assert [c["duration_seconds"] for c in await cards("duration")] == [750, 600, 500, 400, 300, 200]
    files[-1].deleted_at = datetime.now(UTC)
    await db_session.commit()
    assert [c["sort_value"] for c in await cards("resolution_asc")] == [360, 480, 720, 1080, 2160, None]
    assert [c["duration_seconds"] for c in await cards("duration_asc")] == [100, 200, 300, 400, 500, 600]
    assert [c["tmdb_score"] for c in await cards("score")] == [5, 4, 3, 2, 1, None]
    assert [c["tmdb_score"] for c in await cards("score_asc")] == [1, 2, 3, 4, 5, None]


async def test_series_duration_counts_shared_file_once(client, auth_headers, db_session, test_library):
    files = await seed_media(db_session, 2)
    series = MediaItem(kind="series", metadata_library_id=test_library.id, title="Show")
    db_session.add(series)
    await db_session.flush()
    for file in [files[0], files[0], files[1]]:
        episode = MediaItem(kind="episode", series_id=series.id, metadata_library_id=test_library.id)
        db_session.add(episode)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=episode.id, media_file_id=file.id))
    await db_session.commit()
    response = await client.get("/api/v1/items?kind=series&sort=duration", headers=auth_headers)
    assert response.json()[0]["duration_seconds"] == 2000


async def test_stable_shelves_share_only_ranking_and_expire_on_writes(
    db_session, test_library, test_user, admin_user, monkeypatch
):
    from sqlalchemy import update

    from app.models import UserItemState
    from app.services import shelf_cache

    (file,) = await seed_media(db_session, 1)
    (item,) = await attach_file(db_session, file, [test_library])
    row = RecommendationRow(
        library_id=test_library.id, name="Added", visible_on_homepage=True, is_special=True, filter_criteria={}
    )
    db_session.add(row)
    await db_session.commit()
    now = 100
    monkeypatch.setattr(shelf_cache, "monotonic", lambda: now)
    ranks = []

    def record(_connection, _cursor, statement, *_):
        if " AS row_id" in statement:
            ranks.append(statement)

    async def cards(user):
        rows = await get_homepage_rows(user, db_session, seed=now)
        return rows[0].items

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        assert not (await cards(test_user))[0].watched
        assert len(ranks) == 1
        db_session.add(UserItemState(user_id=test_user.id, item_id=item.id, watched=True))
        await db_session.commit()
        now += 1799
        assert (await cards(test_user))[0].watched
        assert not (await cards(admin_user))[0].watched
        assert len(ranks) == 1
        now += 1
        await cards(admin_user)
        assert len(ranks) == 2
        await db_session.execute(update(MediaFile).where(MediaFile.id == file.id).values(deleted_at=datetime.now(UTC)))
        await db_session.commit()
        assert await cards(admin_user) == []
        assert len(ranks) == 3
        file.deleted_at = None
        await db_session.commit()
        assert (await cards(test_user))[0].id == item.id
        assert len(ranks) == 4
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def test_recently_added_looks_up_episodes_by_series(db_session):
    from sqlalchemy import select

    from app.services.catalogue_filters import catalogue_order

    query, _, order = catalogue_order(select(MediaItem.id), "added", 1, 1)
    query = query.where(MediaItem.kind == "series").order_by(*order).limit(20)
    connection = await db_session.connection()
    sql = query.compile(dialect=connection.dialect, compile_kwargs={"literal_binds": True})
    plan = (await connection.exec_driver_sql(f"EXPLAIN QUERY PLAN {sql}")).all()
    assert any("series_id=?" in row[-1] for row in plan), plan


async def test_browse_cache_shares_only_public_order_and_counts(db_session, test_library, test_user, admin_user):
    from app.models import UserItemState
    from app.routers.v1.items import AlphabetQuery, ItemQuery, library_alphabet, list_items

    (file,) = await seed_media(db_session, 1)
    (item,) = await attach_file(db_session, file, [test_library])
    await db_session.commit()
    filters = {"library_id": test_library.id, "kind": "movie", "available_titles": True}
    alphabet = AlphabetQuery.model_validate(filters)
    reads = []

    def record(_connection, _cursor, statement, *_):
        if "ferelix_search_key" in statement:
            reads.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", record)
    try:
        page = ItemQuery.model_validate({**filters, "sort": "title"})
        assert not (await list_items(db_session, test_user, page))[0].watched
        counts = await library_alphabet(db_session, test_user, alphabet)
        assert sum(counts.values()) == 1
        assert len(reads) == 2
        db_session.add(UserItemState(user_id=test_user.id, item_id=item.id, watched=True))
        await db_session.commit()
        page.seed = 123
        assert (await list_items(db_session, test_user, page))[0].watched
        assert not (await list_items(db_session, admin_user, page))[0].watched
        assert await library_alphabet(db_session, admin_user, alphabet) == counts
        assert len(reads) == 2
        personal = AlphabetQuery.model_validate({**filters, "watched": True})
        assert await library_alphabet(db_session, test_user, personal) == counts
        assert await library_alphabet(db_session, admin_user, personal) == {}
        file.deleted_at = datetime.now(UTC)
        await db_session.commit()
        assert await list_items(db_session, test_user, page) == []
        assert await library_alphabet(db_session, test_user, alphabet) == {}
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def test_cached_members_keep_remote_gaps_but_read_live_progress(db_session, test_library, test_user, admin_user):
    from app.models import UserItemState
    from app.services.item_catalogue import _container_states

    series = MediaItem(kind="series", metadata_library_id=test_library.id)
    db_session.add(series)
    await db_session.flush()
    season = MediaItem(
        kind="season",
        metadata_library_id=test_library.id,
        series_id=series.id,
        parent_id=series.id,
        provider_data={"remote_members": [{"episode_number": 1}, {"episode_number": 2}]},
    )
    db_session.add(season)
    await db_session.flush()
    episode = MediaItem(
        kind="episode", metadata_library_id=test_library.id, parent_id=season.id, series_id=series.id, episode_number=1
    )
    db_session.add(episode)
    await db_session.commit()
    ids = [series.id, season.id]
    empty = dict.fromkeys(ids, (2, 0, 0))
    assert await _container_states(db_session, admin_user.id, ids) == empty
    db_session.add(UserItemState(user_id=test_user.id, item_id=episode.id, watched=True, state_revision=4))
    await db_session.commit()
    assert await _container_states(db_session, test_user.id, ids[::-1]) == dict.fromkeys(ids, (2, 1, 4))
    assert await _container_states(db_session, admin_user.id, ids) == empty
    season.provider_data = {}
    await db_session.commit()
    assert await _container_states(db_session, test_user.id, ids) == dict.fromkeys(ids, (1, 1, 4))
