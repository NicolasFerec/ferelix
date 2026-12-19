"""Editorial catalogue remains useful without files and never loads full payloads on cards."""

import io
from datetime import date, datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import Artwork, Library, MediaFile, MediaItem, MediaItemFile, MediaView, MetadataJob, UserItemState
from app.models.media_file import MediaCardSchema
from app.services.item_catalogue import enrich_file_cards, item_cards, playable_title_filter, visible_item_filter
from app.services.item_discovery import attach_file, discover_items, parse_name, recover_absolute_numbers
from app.services.metadata.files import store_artwork


@pytest.mark.parametrize(
    ("filename", "title", "year"),
    [
        ("The.Matrix.1999.1080p.BluRay", "The Matrix", 1999),
        ("2001.A.Space.Odyssey.1968.1080p", "2001 A Space Odyssey", 1968),
        ("1917 (2019) [tmdbid=530915]", "1917", 2019),
    ],
)
def test_discovery_does_not_confuse_title_numbers_with_year(filename, title, year):
    result, actual_year, _ = parse_name(filename)
    assert (result, actual_year) == (title, year)


async def test_discovery_preserves_file_progress_and_owner(db_session, test_user, test_library):
    nested = Library(name="Nested", path=test_library.path + "/films", library_type="movie", metadata_locale="en-US")
    db_session.add(nested)
    await db_session.flush()
    file = MediaFile(
        file_path=nested.path + "/Movie.2020.mkv",
        file_name="Movie.2020.mkv",
        file_size=100,
        file_extension="mkv",
        created_at=datetime(2025, 1, 1),
    )
    db_session.add(file)
    await db_session.flush()
    db_session.add(
        MediaView(
            user_id=test_user.id,
            media_file_id=file.id,
            position_seconds=123,
            duration_seconds=1000,
            resume_active=True,
            watched=False,
        )
    )
    await db_session.flush()
    items = await attach_file(db_session, file, [test_library, nested])
    assert items[0].metadata_library_id == nested.id
    assert items[0].metadata_locale == "en-US"
    assert items[0].first_available_at == datetime(2025, 1, 1)
    assert (await attach_file(db_session, file, [nested, test_library]))[0].id == items[0].id
    view = await db_session.scalar(select(MediaView).where(MediaView.media_file_id == file.id))
    assert view.position_seconds == 123
    assert await db_session.get(UserItemState, (test_user.id, items[0].id)) is not None
    cards = await item_cards(db_session, test_user.id, [items[0].id])
    assert cards[0].year == 2020
    assert cards[0].progress_percent == pytest.approx(12.3)


async def test_all_episodes_visible_including_missing_and_upcoming(client, db_session, test_library, auth_headers):
    series = MediaItem(
        kind="series",
        title="Show",
        metadata_library_id=test_library.id,
        metadata_status="ready",
        hierarchy_complete=True,
        order_confirmed=True,
    )
    db_session.add(series)
    await db_session.flush()
    season = MediaItem(
        kind="season",
        title="Season 1",
        metadata_library_id=test_library.id,
        parent_id=series.id,
        series_id=series.id,
        season_number=1,
        hierarchy_complete=True,
        order_confirmed=True,
    )
    db_session.add(season)
    await db_session.flush()
    episodes = [
        MediaItem(
            kind="episode",
            title=f"Episode {number}",
            metadata_library_id=test_library.id,
            parent_id=season.id,
            series_id=series.id,
            season_number=1,
            episode_number=number,
            metadata_status="ready",
            order_confirmed=True,
            release_date=date.today() + timedelta(days=10) if number == 3 else date(2020, 1, 1),
        )
        for number in range(1, 4)
    ]
    db_session.add_all(episodes)
    await db_session.flush()
    file = MediaFile(file_path=test_library.path + "/e1.mkv", file_name="e1.mkv", file_size=100, file_extension="mkv")
    db_session.add(file)
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=episodes[0].id, media_file_id=file.id))
    await db_session.commit()
    response = await client.get("/api/v1/items", params={"parent_id": season.id}, headers=auth_headers)
    assert response.status_code == 200
    assert [row["availability"] for row in response.json()] == ["available", "missing", "upcoming"]
    missing = await client.get(f"/api/v1/items/{episodes[1].id}", headers=auth_headers)
    assert missing.json()["playable_file_id"] is None


async def test_cards_batch_queries_independent_of_card_count(db_session, test_user, test_library):
    items = [
        MediaItem(
            kind="movie", title=f"Movie {n}", metadata_library_id=test_library.id, overview="large overview" * 10000
        )
        for n in range(50)
    ]
    db_session.add_all(items)
    await db_session.commit()
    counts = []
    statements = []

    def capture(_connection, _cursor, statement, _parameters, _context, _many):
        statements.append(statement)

    engine = db_session.bind.sync_engine
    event.listen(engine, "before_cursor_execute", capture)
    try:
        for size in (1, 50):
            statements.clear()
            await item_cards(db_session, test_user.id, [item.id for item in items[:size]])
            counts.append(len(statements))
            assert not any("media_item.overview" in sql for sql in statements)
        assert counts[0] == counts[1] == 4
    finally:
        event.remove(engine, "before_cursor_execute", capture)


async def test_metadata_mutations_admin_only_and_conflicts(
    client, db_session, test_library, auth_headers, admin_auth_headers
):
    item = MediaItem(kind="movie", title="Before", metadata_library_id=test_library.id)
    db_session.add(item)
    await db_session.commit()
    path = f"/api/v1/dashboard/metadata/items/{item.id}"
    payload = {"expected_revision": 0, "changes": {"overview": ""}, "locked_fields": []}
    assert (await client.patch(path, json=payload, headers=auth_headers)).status_code == 403
    response = await client.patch(path, json=payload, headers=admin_auth_headers)
    assert response.status_code == 200
    assert "overview" in response.json()["locked_fields"]
    assert (await client.patch(path, json=payload, headers=admin_auth_headers)).status_code == 409


async def test_metadata_refresh_includes_episodes_even_for_legacy_nonrecursive_request(
    client, db_session, test_library, admin_auth_headers
):
    series = MediaItem(kind="series", title="Series", metadata_library_id=test_library.id)
    db_session.add(series)
    await db_session.flush()
    season = MediaItem(
        kind="season",
        title="Season",
        metadata_library_id=test_library.id,
        parent_id=series.id,
        series_id=series.id,
        season_number=1,
    )
    db_session.add(season)
    await db_session.commit()
    payload = {"expected_revision": season.revision, "recursive": False}
    path = f"/api/v1/dashboard/metadata/items/{season.id}/refresh"

    response = await client.post(path, json=payload, headers=admin_auth_headers)

    assert response.status_code == 200
    job = await db_session.get(MetadataJob, response.json()["id"])
    assert job is not None
    assert job.item_id == season.id and job.recursive is True
    assert (await client.post(path, json=payload, headers=admin_auth_headers)).status_code == 409


async def test_web_tv_library_creates_episode_hierarchy(db_session, test_library):
    test_library.library_type = "tv_show"
    file = MediaFile(
        file_path=test_library.path + "/Show/Show S01E02.mkv",
        file_name="Show S01E02.mkv",
        file_size=1,
        file_extension=".mkv",
    )
    db_session.add(file)
    await db_session.flush()
    (episode,) = await attach_file(db_session, file, [test_library])
    assert (episode.kind, episode.season_number, episode.episode_number) == ("episode", 1, 2)
    assert (await db_session.get(MediaItem, episode.series_id)).kind == "series"


async def test_absolute_number_without_season(db_session, test_library):
    test_library.library_type = "show"
    file = MediaFile(
        file_path=test_library.path + "/Anime/Anime - 013.mkv",
        file_name="Anime - 013.mkv",
        file_size=100,
        file_extension="mkv",
    )
    db_session.add(file)
    await db_session.flush()
    item = (await attach_file(db_session, file, [test_library]))[0]
    assert item.kind == "episode"
    assert item.season_number is None
    assert item.episode_number == 13
    assert item.order_confirmed


async def test_nested_owner_remains_visible_through_enabled_parent(client, db_session, test_library, auth_headers):
    nested = Library(name="Nested", path=test_library.path + "/nested", library_type="show", enabled=False)
    db_session.add(nested)
    await db_session.flush()
    missing = MediaItem(kind="episode", title="Missing", metadata_library_id=nested.id)
    db_session.add(missing)
    await db_session.commit()
    response = await client.get(
        "/api/v1/items", params={"library_id": test_library.id, "kind": "episode"}, headers=auth_headers
    )
    assert [row["id"] for row in response.json()] == [missing.id]
    test_library.enabled = False
    await db_session.commit()
    assert (await client.get(f"/api/v1/items/{missing.id}", headers=auth_headers)).status_code == 404


async def test_discovery_backlog_ignores_orphans_and_zero_position_is_not_activity(db_session, test_library, test_user):
    orphan = MediaFile(file_path="/orphan/old.mkv", file_name="old.mkv", file_size=100, file_extension="mkv")
    file = MediaFile(file_path=test_library.path + "/New.mkv", file_name="New.mkv", file_size=100, file_extension="mkv")
    db_session.add_all([orphan, file])
    await db_session.flush()
    db_session.add(MediaView(user_id=test_user.id, media_file_id=file.id, position_seconds=0))
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    assert await discover_items(limit=1, session_factory=factory) == 1
    state = await db_session.scalar(select(UserItemState).where(UserItemState.user_id == test_user.id))
    assert state is not None
    assert state.last_activity_at is None
    assert await discover_items(limit=1, session_factory=factory) == 0


async def test_bounded_episode_starts_at_physical_offset_without_resume(db_session, test_library, test_user):
    episodes = [MediaItem(kind="episode", title=f"Episode {n}", metadata_library_id=test_library.id) for n in (1, 2)]
    file = MediaFile(
        file_path=test_library.path + "/double.mkv", file_name="double.mkv", file_size=100, file_extension="mkv"
    )
    db_session.add_all([*episodes, file])
    await db_session.flush()
    db_session.add_all([
        MediaItemFile(item_id=episodes[0].id, media_file_id=file.id, start_seconds=0, end_seconds=1200),
        MediaItemFile(item_id=episodes[1].id, media_file_id=file.id, start_seconds=1200, end_seconds=2400),
    ])
    await db_session.commit()
    cards = await item_cards(db_session, test_user.id, [episodes[1].id])
    assert cards[0].position_seconds == 1200
    assert cards[0].progress_percent == 0
    assert not cards[0].resume_active


async def test_ambiguous_range_does_not_starve_next_discovery_batch(db_session, test_library):
    test_library.library_type = "show"
    for name in ("Show.S01E01-E99.mkv", "Show.S01E02.mkv"):
        db_session.add(
            MediaFile(
                file_path=test_library.path + "/Show/" + name, file_name=name, file_size=100, file_extension="mkv"
            )
        )
    await db_session.commit()
    factory = async_sessionmaker(db_session.bind, expire_on_commit=False)
    assert await discover_items(limit=1, session_factory=factory) == 1
    assert await discover_items(limit=1, session_factory=factory) == 1
    assert await discover_items(limit=1, session_factory=factory) == 0
    episodes = list(
        await db_session.scalars(select(MediaItem).where(MediaItem.kind == "episode").order_by(MediaItem.id))
    )
    assert episodes[0].metadata_status == "needs_identification"
    assert episodes[0].episode_number is None
    assert episodes[1].episode_number == 2


async def test_removing_nested_library_keeps_series_visible_through_parent(
    client, db_session, test_library, auth_headers, admin_auth_headers
):
    nested = Library(name="Nested", path=test_library.path + "/nested", library_type="show")
    db_session.add(nested)
    await db_session.flush()
    file = MediaFile(
        file_path=nested.path + "/Show/Show.S01E01.mkv",
        file_name="Show.S01E01.mkv",
        file_size=100,
        file_extension="mkv",
    )
    db_session.add(file)
    await db_session.flush()
    episode = (await attach_file(db_session, file, [test_library, nested]))[0]
    series_id, season_id = episode.series_id, episode.parent_id
    missing = MediaItem(
        kind="episode",
        title="Missing E2",
        metadata_library_id=nested.id,
        parent_id=season_id,
        series_id=series_id,
        season_number=1,
        episode_number=2,
    )
    db_session.add(missing)
    await db_session.commit()
    missing_id = missing.id
    assert (
        await client.delete(f"/api/v1/dashboard/libraries/{nested.id}", headers=admin_auth_headers)
    ).status_code == 204
    for item_id in (series_id, season_id, missing_id):
        assert (await client.get(f"/api/v1/items/{item_id}", headers=auth_headers)).status_code == 200
    response = await client.get("/api/v1/items", params={"library_id": test_library.id}, headers=auth_headers)
    assert [item["id"] for item in response.json()] == [series_id]


async def test_explicit_provider_ids_override_title_similarity(db_session, test_library):
    linked = []
    for name in (
        "The Same Title (2025) [tmdb-101].mkv",
        "The Same Title (2025) [tmdb-202].mkv",
        "A Renamed Edition (2024) [tmdb-101].mkv",
    ):
        file = MediaFile(file_path=test_library.path + "/" + name, file_name=name, file_size=100, file_extension="mkv")
        db_session.add(file)
        await db_session.flush()
        linked.append((await attach_file(db_session, file, [test_library]))[0])
    assert linked[0].id != linked[1].id
    assert linked[0].id == linked[2].id
    assert linked[1].provider_ids == {"tmdb": "202"}


async def test_absolute_root_uses_release_name(client, db_session, test_library, admin_auth_headers):
    test_library.library_type = "show"
    name = "[Group] Hoshi (2020) - 013v2 [1080p] [1234ABCD].mkv"
    file = MediaFile(file_path=test_library.path + "/" + name, file_name=name, file_size=100, file_extension="mkv")
    db_session.add(file)
    await db_session.flush()
    (episode,) = await attach_file(db_session, file, [test_library])
    series = await db_session.get(MediaItem, episode.series_id)
    assert series.title == "Hoshi"
    assert series.provider_data["year"] == 2020
    assert episode.episode_number == 13
    assert episode.order_confirmed

    await db_session.commit()
    response = await client.get(f"/api/v1/dashboard/metadata/items/{series.id}", headers=admin_auth_headers)
    assert response.status_code == 200
    assert "anime_profile" not in response.json()


async def test_unmatched_status_on_file_cards(db_session, test_library, test_user):

    file = MediaFile(
        file_path=test_library.path + "/Moon.mkv", file_name="Moon.mkv", file_size=10, file_extension="mkv"
    )
    db_session.add(file)
    await db_session.flush()
    (item,) = await attach_file(db_session, file, [test_library])
    item.metadata_status = "needs_identification"
    await db_session.flush()
    (card,) = await enrich_file_cards(db_session, test_user.id, [MediaCardSchema.model_validate(file)])
    assert card.item_id == item.id
    assert card.metadata_status == "needs_identification"


async def test_library_alphabet_and_sort_before_pagination(client, db_session, test_library, auth_headers):
    for title, sort_title, year in [
        ("Zoo", None, 1999),
        ("Été", None, 2020),
        ("300", None, None),
        ("Le Film", "film", 2010),
        ("avion", "", 2000),
    ]:
        db_session.add(
            MediaItem(
                kind="movie",
                metadata_library_id=test_library.id,
                title=title,
                sort_title=sort_title,
                release_date=date(year, 1, 1) if year else None,
            )
        )
    db_session.add(MediaItem(kind="series", metadata_library_id=test_library.id, title="Autre"))
    await db_session.commit()
    params = {"library_id": test_library.id, "kind": "movie"}
    index = await client.get("/api/v1/items/alphabet", headers=auth_headers, params=params)
    assert index.json() == {"#": 1, "A": 1, "E": 1, "F": 1, "Z": 1}

    async def titles(sort, **options):
        response = await client.get("/api/v1/items", headers=auth_headers, params={**params, "sort": sort, **options})
        return [card["title"] for card in response.json()]

    assert await titles("title", skip=1, limit=3) == ["avion", "Été", "Le Film"]
    assert await titles("title_desc") == ["Zoo", "Le Film", "Été", "avion", "300"]
    assert await titles("release") == ["Été", "Le Film", "avion", "Zoo", "300"]


async def test_absolute_series_list_resume_and_gap(client, auth_headers, db_session, test_library, test_user):
    from app.services.continuation import resolve_continuation

    test_library.library_type = "tv_show"
    episodes = {}
    files = {}
    for number in (4, 1, 2):
        name = f"[Group] Echo - {number:03d} [1080p].mkv"
        file = MediaFile(
            file_path=f"{test_library.path}/Echo/{name}",
            file_name=name,
            file_extension="mkv",
            file_size=10,
            duration=100,
        )
        db_session.add(file)
        await db_session.flush()
        (episode,) = await attach_file(db_session, file, [test_library])
        assert episode.episode_number == number
        assert episode.parent_id == episode.series_id
        episodes[number] = episode
        files[number] = file
    root = episodes[1].series_id
    assert root is not None
    db_session.add(UserItemState(user_id=test_user.id, item_id=episodes[1].id, watched=True))
    db_session.add(
        MediaView(
            user_id=test_user.id,
            media_file_id=files[2].id,
            resume_active=True,
            position_seconds=35,
            duration_seconds=100,
        )
    )
    await db_session.commit()
    detail = await client.get(f"/api/v1/items/{root}", headers=auth_headers)
    assert detail.json()["episode_layout"] == "direct"
    rows = await client.get("/api/v1/items", params={"parent_id": root, "kind": "episode"}, headers=auth_headers)
    assert [row["episode_number"] for row in rows.json()] == [1, 2, 4]
    resume = await resolve_continuation(db_session, test_user.id, root)
    assert (resume.item_id, resume.position_seconds) == (episodes[2].id, 35)
    assert (await resolve_continuation(db_session, test_user.id, episodes[1].id, "next")).item_id == episodes[2].id
    assert (await resolve_continuation(db_session, test_user.id, episodes[2].id, "next")).status == "missing"
    db_session.add(UserItemState(user_id=test_user.id, item_id=episodes[2].id, watched=True))
    await db_session.commit()
    assert (await resolve_continuation(db_session, test_user.id, root)).status == "missing"


async def test_recover_unplaced_episode_once(db_session, test_library):
    test_library.library_type = "tv_show"
    name = "Echo - 013.mkv"
    file = MediaFile(file_path=f"{test_library.path}/Echo/{name}", file_name=name, file_extension="mkv", file_size=10)
    db_session.add(file)
    await db_session.flush()
    (episode,) = await attach_file(db_session, file, [test_library])
    episode.episode_number = None
    episode.order_confirmed = False
    episode.metadata_status = "needs_identification"
    episode.locked_fields = ["episode_number"]
    await db_session.commit()
    assert not await recover_absolute_numbers(db_session, test_library)
    episode.locked_fields = []
    await db_session.flush()
    assert await recover_absolute_numbers(db_session, test_library)
    await db_session.commit()
    assert episode.episode_number == 13
    assert await db_session.get(MediaItemFile, (episode.id, file.id))
    assert not await recover_absolute_numbers(db_session, test_library)


async def test_original_title_for_existing_blank_cards(client, db_session, test_library, auth_headers):
    movie = MediaItem(kind="movie", metadata_library_id=test_library.id, title=" \u200b\t", original_title="Wicked")
    other = MediaItem(kind="movie", metadata_library_id=test_library.id, title="Matrix", original_title="The Matrix")
    db_session.add_all([movie, other])
    await db_session.commit()
    params = {"library_id": test_library.id, "kind": "movie"}
    index = await client.get("/api/v1/items/alphabet", headers=auth_headers, params=params)
    assert index.json() == {"M": 1, "W": 1}
    cards = await client.get("/api/v1/items", headers=auth_headers, params={**params, "sort": "title"})
    assert [card["title"] for card in cards.json()] == ["Matrix", "Wicked"]
    detail = await client.get(f"/api/v1/items/{movie.id}", headers=auth_headers)
    assert detail.json()["title"] == "Wicked"


async def test_unowned_titles_require_a_visible_direct_or_related_file(db_session, test_library):
    collection = MediaItem(kind="collection", title="Saga")
    series = MediaItem(kind="series", title="Show")
    orphan = MediaItem(kind="movie", title="No file")
    db_session.add_all([collection, series, orphan])
    await db_session.flush()
    movie = MediaItem(kind="movie", collection_id=collection.id)
    sibling = MediaItem(kind="movie", collection_id=collection.id)
    episode = MediaItem(kind="episode", series_id=series.id)
    season = MediaItem(kind="season", series_id=series.id)
    standalone = MediaItem(kind="movie")
    db_session.add_all([movie, sibling, episode, season, standalone])
    await db_session.flush()
    for item in (movie, episode, standalone):
        name = f"{item.id}.mkv"
        file = MediaFile(file_path=f"{test_library.path}/{name}", file_name=name, file_size=1, file_extension="mkv")
        db_session.add(file)
        await db_session.flush()
        db_session.add(MediaItemFile(item_id=item.id, media_file_id=file.id))
    await db_session.flush()
    query = select(MediaItem.id).where(visible_item_filter(test_library.id))
    expected = {collection.id, series.id, movie.id, sibling.id, episode.id, season.id, standalone.id}
    assert set(await db_session.scalars(query)) == expected
    test_library.enabled = False
    await db_session.flush()
    assert not list(await db_session.scalars(query))


async def test_visibility_does_not_rescan_every_file_link_for_each_unowned_movie(db_session):
    query = select(MediaItem.id).where(MediaItem.kind == "movie", visible_item_filter(), playable_title_filter(1))
    connection = await db_session.connection()
    sql = query.compile(dialect=connection.dialect, compile_kwargs={"literal_binds": True})
    plan = (await connection.exec_driver_sql(f"EXPLAIN QUERY PLAN {sql}")).all()
    assert not any(detail.startswith("SCAN media_item_file") for _, _, _, detail in plan), plan


async def test_card_posters_share_visibility_but_not_bytes_with_originals(
    client, db_session, test_library, auth_headers, tmp_path, monkeypatch
):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    payload = io.BytesIO()
    Image.new("RGB", (780, 1170), "blue").save(payload, "PNG")
    relative, digest = store_artwork(payload.getvalue())
    movie = MediaItem(kind="movie", title="Movie", metadata_library_id=test_library.id)
    db_session.add(movie)
    await db_session.flush()
    db_session.add(Artwork(item_id=movie.id, role="poster", source="local", path=relative, sha256=digest))
    await db_session.commit()
    url = f"/api/v1/items/{movie.id}/images/poster"
    small = url + "?card=true"
    response = await client.get(small, headers=auth_headers)
    assert response.status_code == 200
    with Image.open(io.BytesIO(response.content)) as poster:
        assert poster.size == (300, 450)
    variant = (tmp_path / relative).with_suffix(".w300.webp")
    assert variant.read_bytes() == response.content
    mtime = variant.stat().st_mtime_ns
    assert (await client.get(small, headers=auth_headers)).content == response.content
    assert variant.stat().st_mtime_ns == mtime
    original = await client.get(url, headers=auth_headers)
    assert original.content == (tmp_path / relative).read_bytes()
    assert original.headers["etag"] != response.headers["etag"]
    assert (await client.get(small)).status_code in (401, 403)
    test_library.enabled = False
    await db_session.commit()
    assert (await client.get(small, headers=auth_headers)).status_code == 404
