"""Automatic identification must leave contradictory evidence for manual review."""

import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.models import Library, MediaItem
from app.services.media_names import absolute_episode, movie_literal, movie_name, parse_name, series_source, tag_year
from app.services.metadata.enrichment import _fetch
from app.services.metadata.providers import TMDB
from app.services.metadata.series_matching import identify_series, series_query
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
    candidates = [{"id": 1, "name": "HAPPY!"}]
    episodes = [
        {"episode_number": 1, "name": "Saint Nick"},
        {"episode_number": 2, "name": "What Smiles Are For"},
    ]

    tmdb = series_provider(candidates, {1: {}, 2: {}}, {1: episodes, 2: episodes})
    assert await identify_series(tmdb, "Happy!", "fr-FR", None, files, {}) == "1"
    episodes[1]["episode_number"] = 3
    with pytest.raises(IdentificationRequired):
        await identify_series(tmdb, "Happy!", "fr-FR", None, files, {})
    episodes[1]["episode_number"] = 2
    candidates.append({"id": 2, "name": "Happy", "vote_count": 100000})
    with pytest.raises(IdentificationRequired):
        await identify_series(tmdb, "Happy!", "fr-FR", None, files, {})


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("013", 13),
        ("Echo.013.1080p", 13),
        ("Echo Ep 13", 13),
        ("Echo 013", 13),
        ("Echo S01E02 - 013", None),
        ("Echo - 013 - 014", None),
        ("Echo 1080p", None),
        ("Echo - 2027", None),
        ("Echo - 0", None),
    ],
)
def test_absolute_filenames(name, expected):
    assert absolute_episode(name)[1] == expected


async def test_tmdb_absolute_group_uses_ids_and_order_not_season_sizes(monkeypatch):
    client = TMDB(AsyncMock())
    seasons = [
        MetadataProposal(
            "season",
            {"season_number": n},
            children=[
                MetadataProposal("episode", {"season_number": n, "episode_number": 1, "provider_ids": {"tmdb": str(n)}})
            ],
        )
        for n in (1, 2)
    ]
    get = AsyncMock(
        side_effect=[
            {"results": []},
            {"results": [{"type": 2, "id": "a"}, {"type": 2, "id": "b"}]},
            {"results": [{"type": 2, "id": "a"}]},
            {"groups": [{"episodes": [{"id": 1, "order": 1}, {"id": 2, "order": 0}]}]},
        ]
    )
    monkeypatch.setattr(client, "get", get)
    assert await client.absolute_episodes("42", seasons, {1}) == []
    assert await client.absolute_episodes("42", seasons, {1}) == []
    (episode,) = await client.absolute_episodes("42", seasons, {1})
    assert episode.fields == {"season_number": None, "episode_number": 1, "provider_ids": {"tmdb": "2"}}


@pytest.mark.parametrize(
    ("title", "directory", "expected"),
    [
        ("Ghosts (US", "Ghosts (US) (2021)", ("Ghosts", "US", None)),
        ("Ghosts [FR", "Ghosts [FR] (2021)", ("Ghosts", "FR", None)),
        ("Ghosts (UK)", "Ghosts (UK)", ("Ghosts", "GB", None)),
        ("This Is Us", "This Is Us", ("This Is Us", None, None)),
        ("Paris Police", "Paris Police 1900", ("Paris Police", None, "Paris Police 1900")),
    ],
)
def test_series_folder_origin(title, directory, expected):
    assert series_query(title, 1900 if title == "Paris Police" else 2021, directory) == expected


def series_provider(rows, details, episodes=None):
    tmdb = TMDB(AsyncMock())

    def get(path, **params):
        if path == "search/tv":
            return {"results": rows}
        identifier = int(path.split("/")[1])
        if "/season/" in path:
            return {"episodes": (episodes or {}).get(identifier, [])}
        return {"id": identifier, **details[identifier]}

    tmdb.get = AsyncMock(side_effect=get)
    return tmdb


async def test_country_blocks_even_a_popular_homonym_and_recovers_old_scan(tmp_path):
    rows = [{"id": 1, "name": "Ghosts", "origin_country": ["GB"], "vote_count": 10000}, {"id": 2, "name": "Ghosts"}]
    tmdb = series_provider(rows, {2: {"origin_country": ["US"], "first_air_date": "2021-10-07"}})
    assert await identify_series(tmdb, "Ghosts (US", "fr-FR", 2021, {}, {}, str(tmp_path / "Ghosts (US) (2021)")) == "2"
    assert isinstance(tmdb.get, AsyncMock)
    assert tmdb.get.call_args_list[0].kwargs["query"] == "Ghosts"
    assert not any(c.args[0] == "tv/1" for c in tmdb.get.call_args_list)


@pytest.mark.parametrize("countries", [[], ["GB"]])
async def test_no_country_fallback_even_with_matching_year(countries):
    tmdb = series_provider(
        [{"id": 1, "name": "Ghosts", "first_air_date": "2021-01-01"}], {1: {"origin_country": countries}}
    )
    with pytest.raises(IdentificationRequired):
        await identify_series(tmdb, "Ghosts", "fr-FR", 2021, {}, {}, "/shows/Ghosts (US) (2021)")


async def test_generic_titles_rely_on_runtime_and_season_structure():
    rows = [{"id": 1, "name": "The Boys", "vote_count": 10000}, {"id": 2, "name": "The Boys"}]
    seasons = [{"season_number": 1, "episode_count": 8}]
    files = {(1, i): Path(f"The Boys - S01E0{i} - Episode {i}.mkv") for i in range(1, 5)}
    episodes = {
        key: [{"episode_number": i, "name": f"Episode {i}", "runtime": runtime} for i in range(1, 5)]
        for key, runtime in [(1, 22), (2, 60)]
    }
    tmdb = series_provider(rows, {1: {"seasons": seasons}, 2: {"seasons": seasons}}, episodes)
    assert await identify_series(tmdb, "The Boys", "en-US", None, files, dict.fromkeys(files, 3550.0)) == "2"
    with pytest.raises(IdentificationRequired):
        await identify_series(tmdb, "The Boys", "en-US", None, files, {})


@pytest.mark.parametrize("folder", ["Other (FR) (2021)", "Other (FR) 2021"])
async def test_translation_and_legacy_directory_hint(monkeypatch, folder):
    item = MediaItem(
        kind="series",
        title="Other",
        metadata_locale="fr-FR",
        provider_data={"directory": f"/shows/{folder}", "discovery": {"year": 2021}},
    )
    tmdb = series_provider(
        [{"id": 1, "name": "Autre", "origin_country": ["FR"], "first_air_date": "2021-01-01"}],
        {1: {"translations": {"translations": [{"data": {"name": "Other"}}]}}},
    )
    monkeypatch.setattr(TMDB, "get", tmdb.get)
    fetch = AsyncMock(return_value=MetadataProposal("series"))
    monkeypatch.setattr(TMDB, "fetch", fetch)
    await _fetch(item, None, None, AsyncMock())
    assert fetch.call_args.args[0] == "1"


async def test_numeric_title_retried_without_year():
    tmdb = series_provider(
        [],
        {1: {"seasons": [{"season_number": 1, "episode_count": 3}]}},
        {1: [{"episode_number": i, "runtime": 50} for i in range(1, 4)]},
    )
    assert isinstance(tmdb.get, AsyncMock)
    get = tmdb.get.side_effect
    assert callable(get)

    def search(path, **params):
        if path == "search/tv" and params["query"] == "Paris Police 1900":
            assert "first_air_date_year" not in params
            return {"results": [{"id": 1, "name": "Paris Police 1900", "first_air_date": "2021-02-08"}]}
        return get(path, **params)

    tmdb.get = AsyncMock(side_effect=search)
    files = {(1, i): Path(f"S01E0{i}.mkv") for i in range(1, 4)}
    assert (
        await identify_series(
            tmdb, "Paris Police", "en-US", 1900, files, dict.fromkeys(files, 3000.0), "/shows/Paris Police 1900"
        )
        == "1"
    )


@pytest.mark.parametrize(
    "source", ["Paris Police 1900", "Paris.Police.1900.1080p", "Paris Police 1900 (FR)", "Paris Police (FR) 1900"]
)
async def test_exact_numeric_series_before_probe(source):
    row = {"id": 1, "name": "Paris Police 1900", "first_air_date": "2021-02-08", "origin_country": ["FR"]}
    tmdb = series_provider([row], {1: row})
    files = {(1, 1): Path("S01E01.mkv")}
    assert await identify_series(tmdb, "Paris Police", "en-US", 1900, files, {}, source) == "1"
    assert isinstance(tmdb.get, AsyncMock)
    assert tmdb.get.await_args_list[0].kwargs["query"] == "Paris Police 1900"
    assert "first_air_date_year" not in tmdb.get.await_args_list[0].kwargs


@pytest.mark.parametrize("mode", ["competing", "homonym", "duration", "structure", "wrong year"])
async def test_numeric_series_conflicts(mode):
    rows = [{"id": 1, "name": "Paris Police 1900"}]
    if mode == "competing":
        rows.append({"id": 2, "name": "Paris Police", "first_air_date": "1900-01-01"})
    elif mode == "homonym":
        rows.append({"id": 2, "name": "Paris Police 1900"})
    elif mode == "wrong year":
        rows = [{"id": 1, "name": "Paris Police", "first_air_date": "2021-01-01", "origin_country": ["FR"]}]
    details = {"seasons": [{"season_number": 2, "episode_count": 3}]} if mode == "structure" else {}
    tmdb = series_provider(rows, {1: details, 2: {}}, {1: [{"episode_number": 1, "runtime": 50}]})
    durations = {(1, 1): 600.0} if mode == "duration" else {}
    with pytest.raises(IdentificationRequired):
        await identify_series(
            tmdb,
            "Paris Police",
            "en-US",
            1900,
            {(1, 1): Path("S01E01.mkv")},
            durations,
            "Paris Police 1900 (FR)" if mode == "wrong year" else "Paris Police 1900",
        )


@pytest.mark.parametrize("short_runtime,expected", [(None, None), (99, None), (60, "1")])
async def test_numeric_movie_competition(monkeypatch, short_runtime, expected):
    tmdb = TMDB(AsyncMock())
    search = AsyncMock(side_effect=[[film(1, 1990, "Class of 1999")], [film(2, 1999, "Class of")]])
    monkeypatch.setattr(tmdb, "search", search)
    monkeypatch.setattr(
        tmdb, "get", AsyncMock(side_effect=[{"id": 2, "runtime": short_runtime}, {"id": 1, "runtime": 100}])
    )
    result = tmdb.identify("Class of", "movie", "en-US", 1999, 6000, literal="Class of 1999")
    if expected:
        assert await result == expected
    else:
        with pytest.raises(IdentificationRequired):
            await result


async def test_numeric_movie_from_legacy_discovery(tmp_path, monkeypatch):
    item = MediaItem(
        title="Class of",
        kind="movie",
        metadata_locale="en-US",
        provider_data={"discovery": {"title": "Class of", "year": 1999}},
    )
    search = AsyncMock(side_effect=[[film(1, 1990, "Class of 1999")], []])
    monkeypatch.setattr(TMDB, "search", search)
    fetch = AsyncMock(return_value=MetadataProposal("movie"))
    monkeypatch.setattr(TMDB, "fetch", fetch)
    await _fetch(item, Library(path=str(tmp_path)), tmp_path / "Class.of.1999.mkv", AsyncMock())
    search.assert_any_await("Class of 1999", "movie", "en-US", year=None)
    fetch.assert_awaited_once()


def test_literal_confidence_and_flat_series():
    root = Path("/media")
    for date in ("(1999)", "[1999]"):
        assert movie_literal(root / f"Matrix {date}" / "Matrix.1999.mkv", root, "Matrix", 1999) is None
        assert series_query("Matrix", 1999, f"Matrix {date}") == ("Matrix", None, None)
    assert movie_literal(root / "Matrix.1999.1080p.mkv", root, "Matrix", 1999) == "Matrix 1999"
    assert movie_literal(root / "Matrix.1999.1080p.mkv", root, "Matrix", 1999, bare_only=True) is None
    source = series_source(str(root), [str(root)], root / "Paris.Police.1900.S01E01.mkv")
    assert series_query("Paris Police", 1900, source) == ("Paris Police", None, "Paris Police 1900")


@pytest.mark.parametrize("title", ["1917", "Blade Runner 2049"])
async def test_numeric_movie_without_year(monkeypatch, title):
    tmdb = TMDB(AsyncMock())
    search = AsyncMock(return_value=[film(1, 2019, title)])
    monkeypatch.setattr(tmdb, "search", search)
    assert await tmdb.identify(title, "movie", "en-US", None, None) == "1"
    search.assert_awaited_once_with(title, "movie", "en-US", year=None)


async def test_numeric_series_wrong_date_needs_episode_evidence():
    row = {"id": 1, "name": "Ghosts", "first_air_date": "2021-10-07"}
    files = {(1, i): Path(f"S01E0{i}.mkv") for i in range(1, 4)}
    tmdb = series_provider(
        [row],
        {1: {"seasons": [{"season_number": 1, "episode_count": 3}]}},
        {1: [{"episode_number": i, "runtime": 50} for i in range(1, 4)]},
    )
    assert (
        await identify_series(tmdb, "Ghosts", "en-US", 2020, files, dict.fromkeys(files, 3000.0), "Ghosts 2020") == "1"
    )
    with pytest.raises(IdentificationRequired):
        await identify_series(tmdb, "Ghosts", "en-US", 2020, files, dict.fromkeys(files, 3000.0), "Ghosts (2020)")


@pytest.mark.parametrize("release", [2019, 2020])
async def test_numeric_movie_rejected_by_runtime_checks_recorded_releases(monkeypatch, release):
    tmdb = TMDB(AsyncMock())
    search = AsyncMock(side_effect=[[film(1, 2001, "Moon 2020")], [], [film(2, 2019)], []])
    monkeypatch.setattr(tmdb, "search", search)
    dates = {"results": [{"release_dates": [{"release_date": f"{release}-01-01"}]}]}
    monkeypatch.setattr(
        tmdb,
        "get",
        AsyncMock(side_effect=[{"id": 1, "runtime": 20}, {"id": 2, "runtime": 100, "release_dates": dates}]),
    )
    result = tmdb.identify("Moon", "movie", "en-US", 2020, 6000, literal="Moon 2020")
    if release == 2020:
        assert await result == "2"
    else:
        with pytest.raises(IdentificationRequired):
            await result
    assert [call.kwargs["year"] for call in search.await_args_list] == [None, 2020, 2019, 2021]
