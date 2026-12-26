from datetime import UTC, datetime, timedelta

import pytest

from app.models import MediaFile, MediaItem, MediaItemFile
from app.services.metadata.merge import merge_proposal
from app.services.metadata.providers import tmdb_proposal


@pytest.mark.parametrize("kind", ["series", "movie"])
async def test_tmdb_score_follows_the_identified_title(client, db_session, test_library, auth_headers, kind):
    item = MediaItem(title="Test", kind=kind, metadata_library_id=test_library.id, provider_ids={"tmdb": "42"})
    db_session.add(item)
    await db_session.flush()

    async def score(vote_count=None):
        await db_session.commit()
        response = await client.get(f"/api/v1/items/{item.id}", headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["tmdb_vote_count"] == vote_count
        return response.json()["tmdb_score"]

    def update(votes, average, mode="unlocked"):
        proposal = tmdb_proposal({"id": 42, "vote_count": votes, "vote_average": average}, kind, "fr-FR")
        item.provider_data = merge_proposal(item, proposal, mode)["provider_data"]

    update(0, 0)
    assert await score() is None
    item.provider_data = {"tmdb_score": {"tmdb": "42", "value": 8.267}}
    assert await score() == pytest.approx(8.267)
    update(24, 8.267, "missing")
    assert await score(24) == pytest.approx(8.267)
    update(30, 8.1, "missing")
    assert await score(24) == pytest.approx(8.267)
    update(30, 8.1)
    assert await score(30) == pytest.approx(8.1)
    item.provider_ids = {"tmdb": "43"}
    assert await score() is None
    item.provider_ids = {"tmdb": "42"}
    update(0, 0)
    assert await score() is None


async def test_tmdb_score_on_all_card_types(db_session, test_library, test_user):
    from app.services.catalogue import media_card
    from app.services.item_catalogue import enrich_file_cards, item_cards

    items = []
    for kind in ("movie", "series", "season", "episode"):
        item = MediaItem(title=kind, kind=kind, metadata_library_id=test_library.id, provider_ids={"tmdb": "42"})
        payload = {"id": 42, "vote_average": 8.5}
        if kind != "season":
            payload["vote_count"] = 100
        proposal = tmdb_proposal(payload, kind, "fr-FR")
        db_session.add(item)
        await db_session.flush()
        item.provider_data = merge_proposal(item, proposal)["provider_data"]
        items.append(item)
    file = MediaFile(
        file_path=f"{test_library.path}/video.mkv", file_name="video.mkv", file_extension=".mkv", file_size=42
    )
    db_session.add(file)
    await db_session.flush()
    db_session.add(MediaItemFile(item_id=items[-1].id, media_file_id=file.id))
    await db_session.commit()

    async def scores():
        cards = await item_cards(db_session, test_user.id, [item.id for item in items])
        legacy = await enrich_file_cards(db_session, test_user.id, [media_card(file, None)])
        assert legacy[0].tmdb_score == cards[-1].tmdb_score
        return [card.tmdb_score for card in cards]

    assert await scores() == [8.5] * 4
    items[-1].provider_ids = {"tmdb": "43"}
    await db_session.commit()
    assert await scores() == [8.5, 8.5, 8.5, None]


@pytest.mark.parametrize(
    ("raw", "status"),
    [
        ("Returning Series", "returning"),
        ("Planned", "planned"),
        ("In Production", "production"),
        ("Ended", "ended"),
        ("Canceled", "canceled"),
        ("Cancelled", "canceled"),
        ("Pilot", "pilot"),
        ("Unknown", None),
    ],
)
async def test_series_status_follows_association(client, db_session, test_library, auth_headers, raw, status):
    item = MediaItem(title="Show", kind="series", metadata_library_id=test_library.id, provider_ids={"tmdb": "42"})
    db_session.add(item)
    await db_session.flush()
    proposal = tmdb_proposal({"id": 42, "status": raw}, "series", "fr-FR")
    item.provider_data = merge_proposal(item, proposal)["provider_data"]
    assert bool(item.provider_data.get("series_ended")) == (status in {"ended", "canceled"})
    await db_session.commit()
    response = await client.get(f"/api/v1/items/{item.id}", headers=auth_headers)
    assert response.json()["series_status"] == status
    params = {"library_id": test_library.id, "kind": "series"}
    cards = await client.get("/api/v1/items", params=params, headers=auth_headers)
    assert cards.json()[0]["series_status"] == status
    item.provider_ids = {"tmdb": "43"}
    await db_session.commit()
    response = await client.get(f"/api/v1/items/{item.id}", headers=auth_headers)
    assert response.json()["series_status"] is None
    cards = await client.get("/api/v1/items", params=params, headers=auth_headers)
    assert cards.json()[0]["series_status"] is None


@pytest.mark.parametrize(
    ("status", "offset", "expected", "previous"),
    [
        ("Returning Series", -1, "returning", None),
        ("Returning Series", 0, "airing", None),
        ("Returning Series", 6, "airing", None),
        ("Returning Series", 7, "returning", None),
        ("Returning Series", 8, "airing", -1),
        ("Returning Series", 13, "airing", -1),
        ("Returning Series", 13, "returning", -2),
        ("Returning Series", 8, "returning", -90),
        ("Ended", 8, "ended", -1),
        ("Ended", 0, "ended", None),
    ],
)
async def test_series_airing_window(client, db_session, test_library, auth_headers, status, offset, expected, previous):
    item = MediaItem(title="Show", kind="series", metadata_library_id=test_library.id, provider_ids={"tmdb": "42"})
    db_session.add(item)
    await db_session.flush()
    day = datetime.now(UTC).date() + timedelta(days=offset)
    key = "last_episode_to_air" if offset <= 0 else "next_episode_to_air"
    payload = {"id": 42, "status": status, key: {"air_date": day.isoformat()}}
    if previous is not None:
        payload["last_episode_to_air"] = {"air_date": (day + timedelta(days=previous - offset)).isoformat()}
    item.provider_data = merge_proposal(item, tmdb_proposal(payload, "series", "fr-FR"))["provider_data"]
    await db_session.commit()
    response = await client.get(f"/api/v1/items/{item.id}", headers=auth_headers)
    assert response.json()["series_status"] == expected
