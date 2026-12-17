"""Automatic identification must leave contradictory evidence for manual review."""

import subprocess
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.models import MediaItem
from app.services.media_names import absolute_episode, movie_name, parse_name, tag_year
from app.services.metadata.enrichment import _fetch
from app.services.metadata.providers import TMDB, AniDB, AnimeTypeMismatch
from app.services.metadata.types import IdentificationRequired, MatchCandidate, MetadataProposal


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Dune.2021.MULTI.1080p", ("Dune", 2021)),
        ("1917", ("1917", None)),
        ("2001.A.Space.Odyssey", ("2001 A Space Odyssey", None)),
        ("Blade Runner 2049", ("Blade Runner 2049", None)),
        ("Dune.2021.2160p", ("Dune", 2021)),
        ("Class of 1999 (1990)", ("Class of 1999", 1990)),
    ],
)
def test_title_numbers(name, expected):
    assert parse_name(name)[:2] == expected


def test_folder_evidence():
    root = Path("/movies")
    folder = root / "Solaris (1972) [tmdbid=593]"
    assert movie_name(folder / "Solaris.mkv", root) == ("Solaris", 1972, {"tmdb": "593"})
    assert movie_name(folder / "Solaris (2002).mkv", root) == ("Solaris", 2002, {})
    assert movie_name(folder / "Solaris.mkv", folder) == ("Solaris", None, {})
    assert movie_name(folder / "Moon.mkv", root) == ("Moon", None, {})


async def test_nfo_year_guides_identification_without_inventing_a_date(tmp_path, monkeypatch):
    path = tmp_path / "Moon.mkv"
    path.with_suffix(".nfo").write_text("<movie><year>2009</year></movie>")
    identify = AsyncMock(return_value="1")
    monkeypatch.setattr(TMDB, "identify", identify)
    monkeypatch.setattr(TMDB, "fetch", AsyncMock(return_value=MetadataProposal("movie")))
    result = await _fetch(MediaItem(title="Moon", kind="movie", metadata_locale="fr-FR"), None, path, AsyncMock())
    identify.assert_awaited_once_with("Moon", "movie", "fr-FR", 2009, None)
    assert "release_date" not in result.fields


def test_tag_year_ignores_encode_time(tmp_path, monkeypatch):
    path = tmp_path / "Moon.mkv"
    path.touch()
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(
            [], 0, b'{"format":{"tags":{"DATE_RELEASED":"2009-01-03","creation_time":"2023-12-01"}}}'
        ),
    )
    assert tag_year(path) == 2009


def film(i, year=2020, title="Moon"):
    return MatchCandidate("tmdb", str(i), "movie", title, "", year)


async def test_english_name_and_local_details(monkeypatch):
    tmdb = TMDB(AsyncMock())
    get = AsyncMock(
        side_effect=[
            {"results": [{"id": 1, "title": "Lune", "release_date": "2020-05-01"}]},
            {"results": [{"id": 1, "title": "Moon", "release_date": "2020-05-01"}]},
            {"id": 1, "runtime": 100},
        ]
    )
    monkeypatch.setattr(tmdb, "get", get)
    assert await tmdb.identify("Moon", "movie", "fr-FR", 2020, 96 * 60) == "1"
    assert [call.kwargs["language"] for call in get.await_args_list] == ["fr-FR", "en-US", "fr-FR"]
    assert get.await_args_list[0].kwargs["primary_release_year"] == 2020


@pytest.mark.parametrize(("second", "expected"), [(7, "1"), (99, None), (None, None)])
async def test_homonyms(monkeypatch, second, expected):
    tmdb = TMDB(AsyncMock())
    monkeypatch.setattr(tmdb, "search", AsyncMock(return_value=[film(1), film(2)]))
    monkeypatch.setattr(tmdb, "get", AsyncMock(side_effect=[{"id": 1, "runtime": 100}, {"id": 2, "runtime": second}]))
    if expected:
        assert await tmdb.identify("Moon", "movie", "en-US", 2020, 6000) == expected
    else:
        with pytest.raises(IdentificationRequired):
            await tmdb.identify("Moon", "movie", "en-US", 2020, 6000)


@pytest.mark.parametrize("release", [2019, 2020])
async def test_runtime_conflict_checks_both_neighbours_and_recorded_release(monkeypatch, release):
    tmdb = TMDB(AsyncMock())
    search = AsyncMock(side_effect=[[film(1)], [], [film(2, 2021)]])
    monkeypatch.setattr(tmdb, "search", search)
    dates = {"results": [{"release_dates": [{"release_date": f"{release}-01-01"}]}]}
    monkeypatch.setattr(
        tmdb,
        "get",
        AsyncMock(side_effect=[{"id": 1, "runtime": 20}, {"id": 2, "runtime": 100, "release_dates": dates}]),
    )
    if release == 2020:
        assert await tmdb.identify("Moon", "movie", "en-US", 2020, 6000) == "2"
    else:
        with pytest.raises(IdentificationRequired):
            await tmdb.identify("Moon", "movie", "en-US", 2020, 6000)
    assert [call.kwargs["year"] for call in search.await_args_list] == [2020, 2019, 2021]


def test_anime_absolute():
    assert absolute_episode("[Group] 星 - 013v2 [1080p] [1234ABCD]") == ("星", 13)
    assert absolute_episode("Series - 2022 [720p]")[1] is None
    assert absolute_episode("Series - SP01")[1] is None
    assert absolute_episode("Series OVA - 02")[1] is None


async def test_anime_alias_type_and_year(monkeypatch):
    http = AsyncMock()
    http.cached.return_value = {
        "titles": [
            {
                "id": str(i),
                "titles": [
                    {"title": "星", "language": "ja"},
                    {"title": "Hoshi", "language": "x-jat"},
                    {"title": "Étoile", "language": "fr"},
                ],
            }
            for i in range(1, 4)
        ]
    }
    client = AniDB(http)
    assert (await client.search("星", "series", "fr-FR"))[0].title == "Étoile"
    monkeypatch.setattr(
        client,
        "fetch",
        AsyncMock(
            side_effect=[
                AnimeTypeMismatch(),
                MetadataProposal("series", {"release_date": date(2001, 1, 1)}),
                MetadataProposal("series", {"release_date": date(2020, 1, 1)}),
            ]
        ),
    )
    assert await client.identify("Hoshi", "series", "fr-FR", 2020) == "3"
    with pytest.raises(IdentificationRequired):
        await client.identify("Hoshi", "series", "fr-FR", None)


async def test_anime_short_alias_is_manual_only():
    http = AsyncMock()
    http.cached.return_value = {
        "titles": [{"id": "1", "titles": [{"title": "ABC", "type": "short", "language": "en"}]}]
    }
    client = AniDB(http)
    assert (await client.search("ABC", "series", "en-US"))[0].provider_id == "1"
    with pytest.raises(IdentificationRequired):
        await client.identify("ABC", "series", "en-US", None)


async def test_local_homonym_does_not_hide_english_release(monkeypatch):
    tmdb = TMDB(AsyncMock())
    search = AsyncMock(side_effect=[[film(1)], [film(1), film(2)]])
    monkeypatch.setattr(tmdb, "search", search)
    monkeypatch.setattr(tmdb, "get", AsyncMock(side_effect=[{"id": 1, "runtime": 8}, {"id": 2, "runtime": 100}]))
    assert await tmdb.identify("Moon", "movie", "fr-FR", 2020, 6000) == "2"
    assert [call.kwargs["year"] for call in search.await_args_list] == [2020, 2020]


async def test_undated_series_needs_two_matching_coordinates_and_unique_identity():
    files = {
        (1, 1): Path("Happy! - S01E01 - Saint Nick.mkv"),
        (1, 2): Path("Happy! - S01E02 - What Smiles Are For.mkv"),
    }
    tmdb = TMDB(AsyncMock())
    first = MatchCandidate("tmdb", "1", "series", "HAPPY!", year=2017)
    tmdb.search = AsyncMock(return_value=[first])
    tmdb.get = AsyncMock(
        return_value={
            "episodes": [
                {"episode_number": 1, "name": "Saint Nick"},
                {"episode_number": 2, "name": "What Smiles Are For"},
            ]
        }
    )
    assert await tmdb.identify_by_episodes("Happy!", "fr-FR", files) == "1"
    tmdb.get.return_value["episodes"][1]["episode_number"] = 3
    with pytest.raises(IdentificationRequired):
        await tmdb.identify_by_episodes("Happy!", "fr-FR", files)
    tmdb.get.reset_mock()
    tmdb.search.return_value.append(MatchCandidate("tmdb", "2", "series", "Happy", year=2020))
    with pytest.raises(IdentificationRequired):
        await tmdb.identify_by_episodes("Happy!", "fr-FR", files)
    tmdb.get.assert_not_awaited()
