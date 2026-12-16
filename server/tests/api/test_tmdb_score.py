import pytest

from app.models import MediaItem
from app.services.metadata.merge import merge_proposal
from app.services.metadata.providers import tmdb_proposal


@pytest.mark.parametrize("kind", ["series", "movie"])
async def test_tmdb_score_follows_the_identified_title(client, db_session, test_library, auth_headers, kind):
    item = MediaItem(title="Test", kind=kind, metadata_library_id=test_library.id, provider_ids={"tmdb": "42"})
    db_session.add(item)
    await db_session.flush()

    async def score():
        await db_session.commit()
        response = await client.get(f"/api/v1/items/{item.id}", headers=auth_headers)
        assert response.status_code == 200
        return response.json()["tmdb_score"]

    def update(votes, average, mode="unlocked"):
        proposal = tmdb_proposal({"id": 42, "vote_count": votes, "vote_average": average}, kind, "fr-FR")
        item.provider_data = merge_proposal(item, proposal, mode)["provider_data"]

    update(0, 0)
    assert await score() is None
    update(24, 8.267, "missing")
    assert await score() == pytest.approx(8.267)
    update(30, 8.1, "missing")
    assert await score() == pytest.approx(8.267)
    update(30, 8.1)
    assert await score() == pytest.approx(8.1)
    item.provider_ids = {"tmdb": "43"}
    assert await score() is None
    item.provider_ids = {"tmdb": "42"}
    update(0, 0)
    assert await score() is None
