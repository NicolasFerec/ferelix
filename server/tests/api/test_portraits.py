"""Credit data and viewer-triggered portrait caching."""

import io
from unittest.mock import AsyncMock, Mock

from PIL import Image

from app.models import MediaItem
from app.services.metadata import engine
from app.services.metadata.files import export_nfo, read_nfo
from app.services.metadata.providers import AniDB, tmdb_proposal


def cast():
    data = {
        "id": 7,
        "credits": {
            "cast": [{"id": 9, "name": "Ada", "character": "The Captain", "profile_path": "/Actor_9.jpg"}],
            "crew": [{"id": 10, "name": "Alex", "job": "Director", "department": "Directing"}],
        },
    }
    return tmdb_proposal(data, "movie", "fr-FR").fields["credits"]


async def test_portrait_requires_visible_credit_and_reuses_webp(
    client, db_session, test_library, auth_headers, tmp_path, monkeypatch
):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    buffer = io.BytesIO()
    Image.new("RGB", (185, 278), "navy").save(buffer, format="JPEG")
    fetch = Mock(return_value=buffer.getvalue())
    monkeypatch.setattr(engine, "download", fetch)
    movie = MediaItem(title="Film", kind="movie", metadata_library_id=test_library.id, credits=cast())
    db_session.add(movie)
    await db_session.commit()
    url = f"/api/v1/items/{movie.id}"
    response = await client.get(url, headers=auth_headers)
    actor, director = response.json()["credits"]
    assert actor["role"] == "The Captain" and actor["group"] == "cast"
    assert "portrait" not in actor and director["group"] == "director"
    portrait = actor["portrait_url"]
    assert portrait.startswith(url + "/portraits/")
    assert (await client.get(portrait)).status_code in (401, 403)
    assert (await client.get(portrait + "x", headers=auth_headers)).status_code == 404
    fetch.assert_not_called()
    for _ in range(2):
        image = await client.get(portrait, headers=auth_headers)
        assert image.status_code == 200
        assert image.headers["content-type"] == "image/webp"
        assert Image.open(io.BytesIO(image.content)).size == (185, 278)
    fetch.assert_called_once_with("https://image.tmdb.org/t/p/w185/Actor_9.jpg")
    test_library.enabled = False
    await db_session.commit()
    assert (await client.get(portrait, headers=auth_headers)).status_code == 404


async def test_episode_regular_cast_and_guests(client, db_session, test_library, auth_headers):
    show = MediaItem(title="Show", kind="series", metadata_library_id=test_library.id, credits=cast())
    db_session.add(show)
    await db_session.flush()
    guests = tmdb_proposal(
        {"id": 33, "guest_stars": [{"id": 11, "name": "Sam", "character": "Visitor"}]}, "episode", "fr-FR"
    ).fields["credits"]
    episode = MediaItem(
        title="Episode", kind="episode", series_id=show.id, metadata_library_id=test_library.id, credits=guests
    )
    db_session.add(episode)
    await db_session.commit()
    url = f"/api/v1/items/{episode.id}"
    credits = (await client.get(url, headers=auth_headers)).json()["credits"]
    assert credits[0]["portrait_url"].startswith(f"/api/v1/items/{show.id}/")
    assert credits[-1]["role"] == "Visitor"
    episode.locked_fields = ["credits"]
    await db_session.commit()
    assert len((await client.get(url, headers=auth_headers)).json()["credits"]) == 1


def test_nfo_portraits_only_trusted_hosts(tmp_path):
    path = tmp_path / "movie.nfo"
    item = MediaItem(kind="movie", title="Film", revision=1, credits=cast())
    export_nfo(item, path)
    assert read_nfo(path, "movie", "fr").fields["credits"][0]["portrait"] == cast()[0]["portrait"]
    path.write_text("<movie><actor><name>A</name><thumb>https://untrusted.invalid/a.jpg</thumb></actor></movie>")
    assert read_nfo(path, "movie", "fr").fields["credits"][0]["portrait"] is None


async def test_anime_uses_voice_actor_picture(monkeypatch):
    monkeypatch.setenv("FERELIX_ANIDB_CLIENT", "ferelix")
    http = AsyncMock()
    http.anidb.return_value = """<anime id="7"><type>Movie</type><titles><title xml:lang="en" type="main">Film</title></titles>
    <characters><character><name>Fox</name><seiyuu id="2" picture="person.jpg">Aya</seiyuu></character></characters>
    <creators><name type="Direction">A</name><name type="Music">B</name></creators></anime>"""
    result = await AniDB(http).fetch("7", "movie", "fr-FR")
    actor = result.fields["credits"][0]
    assert actor["portrait"] == "https://cdn.anidb.net/images/main/person.jpg"
    assert actor["role"] == "Fox"
    assert [row["role"] for row in result.fields["credits"]] == ["Fox", "Director"]


def test_directors_survive_crew_limit():
    crew = [{"name": f"Person {n}", "job": "Editor"} for n in range(175)]
    crew.extend([{"name": "Lana", "job": "Director"}, {"name": "Lilly", "job": "Director"}])
    proposal = tmdb_proposal({"id": 603, "credits": {"crew": crew}}, "movie", "fr-FR")
    credits = proposal.fields["credits"]
    assert len(credits) == 2
    assert [row["name"] for row in credits if row["role"] == "Director"] == ["Lana", "Lilly"]


def test_nfo_omits_writers_and_preserves_a_character_named_director(tmp_path):
    path = tmp_path / "movie.nfo"
    path.write_text(
        "<movie><actor><name>A</name><role>Director</role></actor><director>B</director><writer>C</writer></movie>"
    )
    credits = read_nfo(path, "movie", "fr").fields["credits"]
    assert [row["name"] for row in credits] == ["A", "B"]
    export_nfo(MediaItem(kind="movie", title="Film", revision=1, credits=credits), path)
    assert "<director>B</director>" in path.read_text()
    assert "<name>A</name>" in path.read_text()
