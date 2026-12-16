"""The library region determines which rating is shown, independently of UI language."""

from app.models import MediaItem
from app.services.item_catalogue import movie_age_rating
from app.services.metadata.merge import merge_proposal
from app.services.metadata.providers import tmdb_proposal


def ratings(fr="TP"):
    return tmdb_proposal(
        {
            "id": 603,
            "release_dates": {
                "results": [
                    {
                        "iso_3166_1": "FR",
                        "release_dates": [
                            {"type": 5, "certification": "12"},
                            {"type": 3, "certification": " "},
                            {"type": 3, "certification": fr},
                        ],
                    },
                    {"iso_3166_1": "CA", "release_dates": [{"type": 3, "certification": "14A"}]},
                    {"iso_3166_1": "US", "release_dates": [{"type": 3, "certification": "PG-13"}]},
                ]
            },
        },
        "movie",
        "fr-FR",
    )


async def test_regional_rating_on_movie_detail(client, db_session, test_library, auth_headers):
    movie = MediaItem(
        title="Film",
        kind="movie",
        metadata_library_id=test_library.id,
        metadata_locale="fr-FR",
        provider_ids={"tmdb": "603"},
    )
    db_session.add(movie)
    await db_session.flush()
    movie.provider_data = merge_proposal(movie, ratings())["provider_data"]
    for locale, expected in [
        ("fr-FR", "TP"),
        ("fr-CA", "14A"),
        ("en-CA", "14A"),
        ("en-US", "PG-13"),
        ("en-GB", None),
        ("fr", None),
    ]:
        movie.metadata_locale = locale
        await db_session.commit()
        response = await client.get(f"/api/v1/items/{movie.id}", headers=auth_headers)
        assert response.status_code == 200
        assert response.json()["age_rating"] == expected
    movie.metadata_locale = "fr-FR"
    movie.provider_data = merge_proposal(movie, ratings("16"), mode="missing")["provider_data"]
    assert movie_age_rating(movie) == "TP"
    movie.provider_data = merge_proposal(movie, ratings("16"))["provider_data"]
    assert movie_age_rating(movie) == "16"
    movie.provider_ids = {"tmdb": "604"}
    assert movie_age_rating(movie) is None
