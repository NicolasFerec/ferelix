from unittest.mock import AsyncMock

import pytest

from app.models import MediaItem
from app.services.metadata.merge import merge_proposal
from app.services.metadata.providers import TMDB
from app.services.metadata.trailers import select_trailers

EN = {"type": "Trailer", "site": "YouTube", "key": "FVI84Dfx2-I", "iso_639_1": "en", "official": True}
FR = {**EN, "iso_639_1": "fr", "iso_3166_1": "FR", "key": "8xx91zoASLY"}
CA = {**FR, "iso_3166_1": "CA", "site": "Vimeo", "key": "123456789"}


def test_trailer_region_language_and_safe_fallback():
    videos = [EN, FR, CA]
    assert select_trailers(videos, "fr-CA")[0]["key"] == CA["key"]
    assert select_trailers(videos, "fr-FR")[0]["key"] == FR["key"]
    assert select_trailers([EN, FR], "fr-CA")[0]["key"] == FR["key"]
    assert select_trailers(videos, "es-ES")[0]["key"] == EN["key"]
    assert (
        select_trailers([{**FR, "type": "Clip"}, {**FR, "key": "../unsafe"}, {**FR, "site": "other"}, CA], "en-US")
        == []
    )


@pytest.mark.parametrize("kind", ["movie", "series"])
async def test_trailer_on_detail(client, db_session, test_library, auth_headers, kind):
    service = TMDB(AsyncMock(), "token")
    service.get = AsyncMock(return_value={"id": 42, "seasons": [], "videos": {"results": [EN, FR, CA]}})
    proposal = await service.fetch("42", kind, "fr-CA")
    service.get.assert_awaited_once()
    assert service.get.await_args is not None
    assert "videos" in service.get.await_args.kwargs["append_to_response"].split(",")
    assert service.get.await_args.kwargs["include_video_language"] == "fr,en"
    item = MediaItem(
        title="Test",
        kind=kind,
        metadata_locale="fr-CA",
        metadata_library_id=test_library.id,
        provider_ids={"tmdb": "42"},
    )
    db_session.add(item)
    await db_session.flush()
    item.provider_data = merge_proposal(item, proposal, "missing")["provider_data"]

    async def detail():
        await db_session.commit()
        response = await client.get(f"/api/v1/items/{item.id}", headers=auth_headers)
        assert response.status_code == 200
        return response.json()["trailer"]

    trailer = await detail()
    assert trailer["url"] == "https://vimeo.com/123456789"
    assert trailer["embed_url"].startswith("https://player.vimeo.com/video/123456789?")
    assert trailer["language"] == "fr"
    item.metadata_locale = "en-US"
    assert await detail() is None
    item.metadata_locale = "fr-CA"
    item.provider_ids = {"tmdb": "43"}
    assert await detail() is None
    item.provider_ids = {"tmdb": "42"}
    proposal.trailers = []
    item.provider_data = merge_proposal(item, proposal)["provider_data"]
    assert await detail() is None


def test_ranked_trailers_and_teaser_fallback():
    teaser = {**FR, "type": "Teaser", "key": "123456789ab"}
    results = select_trailers([teaser, EN, FR, CA, FR], "fr-CA")
    assert [r["key"] for r in results] == [CA["key"], FR["key"], EN["key"], teaser["key"]]
    assert select_trailers([teaser], "fr-CA")[0]["kind"] == "Teaser"
