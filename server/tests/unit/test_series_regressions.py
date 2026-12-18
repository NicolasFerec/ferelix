"""Small, offline reproductions of the 22 unmatched series from the December scan."""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.models import Library, MediaItem
from app.services.media_names import parse_name
from app.services.metadata import managers
from app.services.metadata.engine import _diagnose
from app.services.metadata.enrichment import _fetch
from app.services.metadata.episode_order import arrange
from app.services.metadata.merge import merge_proposal
from app.services.metadata.providers import TMDB
from app.services.metadata.series_matching import identify_series
from app.services.metadata.types import IdentificationRequired, MetadataProposal

# Original folder, Sonarr TVDB/IMDb, TMDB ID and title. Never put these aliases in production code.
CATALOGUE = [
    ("Dancing with the Stars [FR] (2011)", 249598, "tt1867711", 68298, "Danse avec les stars"),
    ("Dead Cells - The Animated Series", 436105, "tt32869408", 229359, "Dead Cells : Immortalis"),
    ("Don't Do This, Don't Do That (2007)", 80977, "tt1101174", 35690, "Fais pas ci, fais pas ça"),
    ("In Love in Berlin (2005)", 153731, "tt0447812", 3947, "Le Destin de Lisa"),
    ("In Therapy (FR) (2021)", 369954, "tt11080216", 95428, "En thérapie"),
    ("Kim Kong", 327326, "tt6217122", 73908, "Kim Kong"),
    ("LOL - Last One Laughing (FR)", 400292, "tt13696152", 122228, "LOL : Qui rit, sort !"),
    ("La Flamme", 371079, "tt13286778", 94626, "La Flamme"),
    ("Leo Mattei, Special Unit (2013)", 276178, "tt3371556", 65377, "Léo Matteï, Brigade des mineurs"),
    ("Lost", 73739, "tt0411008", 4607, "Lost : Les Disparus"),
    ("Love is in the Meadow (2005)", 249952, "tt1255201", 109954, "L'amour est dans le pré"),
    ("Money Heist", 327417, "tt6468322", 71446, "La casa de papel"),
    ("Monster (2022)", 389492, "tt13207736", None, "Monster"),
    ("One Of Us", 419720, "tt25367018", 217575, "Lycée Toulouse-Lautrec"),
    ("One Step Forward", 144491, "tt0338639", 6798, "Un, dos, tres"),
    ("Paris Police 1900", 387541, "tt10840070", 93911, "Paris Police 1900"),
    ("Sex!fy (2021)", 399966, "tt14315542", 100226, "Sexify"),
    ("The Red Band Society (FR) (2018)", 340945, "tt6563110", 76708, "Les Bracelets rouges"),
    ("The Substitute (2021)", 399771, "tt14315926", 121622, "Le Remplaçant"),
    ("This Is England", 187351, "tt1685471", 33933, "This Is England '86"),
    ("This Is Us (FR) (2021)", 375985, "tt11469136", 97856, "Je te promets"),
    ("Totally Spies! (2001)", 77625, "tt0283226", 2808, "Totally Spies !"),
]


@pytest.mark.parametrize("folder,tvdb,imdb,identifier,name", CATALOGUE)
async def test_exact_folder_identity(tmp_path, monkeypatch, folder, tvdb, imdb, identifier, name):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    config = managers.Credentials.model_validate({
        "url": "http://sonarr:8989",
        "api_key": "test",
        "local_root": "/shows",
        "remote_root": "/media/TV",
    })
    managers.configure("sonarr", config)
    monkeypatch.setattr(
        managers,
        "_download",
        lambda *_: [
            {"path": "/media/TV/" + folder, "tvdbId": tvdb, "imdbId": imdb},
            {"path": "/media/TV/" + folder + " 2", "tvdbId": 1},
        ],
    )
    title, year, _ = parse_name(folder)
    item = MediaItem(kind="series", title=title, metadata_locale="fr-FR", provider_data={"year": year})

    def get(path, **kwargs):
        if path in {f"find/{imdb}", f"find/{tvdb}"}:
            return {"tv_results": [{"id": identifier}] if identifier else []}
        assert path == f"tv/{identifier}"
        return {"id": identifier, "name": name, "origin_country": ["FR"], "seasons": []}

    mock = AsyncMock(side_effect=get)
    monkeypatch.setattr(TMDB, "get", mock)
    result = _fetch(item, Library(path="/shows"), Path("/shows") / folder, AsyncMock())
    if not identifier:
        with pytest.raises(IdentificationRequired):
            await result
        return
    proposal = await result
    assert proposal.fields["title"] == name
    assert proposal.fields["provider_ids"]["tmdb"] == str(identifier)
    assert [c.args[0] for c in mock.await_args_list] == [f"find/{imdb}", f"find/{tvdb}", f"tv/{identifier}"]


def positions(title, counts):
    return {(s, n): Path(f"{title} - S{s:02}E{n:02}.mkv") for s, c in enumerate(counts, 1) for n in range(1, c + 1)}


@pytest.mark.parametrize(
    "title,filename,query,year,actual,counts,minutes",
    [
        ("Kim Kong", "Kim Kong", "Kim Kong", None, 2017, [3], [44.8, 51.1, 46]),
        (
            "Dead Cells - The Animated Series",
            "Dead Cells - Immortalis",
            "Dead Cells - Immortalis",
            None,
            2024,
            [10],
            [8] * 10,
        ),
        ("Sex!fy", "Sex!fy", "Sexify", 2021, 2021, [8, 8], [45] * 16),
        ("Leo Mattei, Special Unit", "Leo Mattei, Special Unit", "Leo Mattei", 2013, 2013, [2, 4, 6], [48] * 12),
        ("Totally Spies!", "Totally Spies!", "Totally Spies!", 2001, 2002, [26] * 7 + [14], [22] * 196),
        ("One Of Us", "One Of Us", "One Of Us", None, 2023, [6, 6], [49] * 12),
    ],
)
async def test_autonomous_search(title, filename, query, year, actual, counts, minutes):
    tmdb = TMDB(AsyncMock())
    files = positions(filename, counts)
    other = title == "One Of Us"

    def get(path, **params):
        if path == "search/tv":
            if params["query"] != query or params.get("first_air_date_year", actual) != actual:
                return {"results": []}
            rows = [{"id": i, "name": "Other"} for i in range(1, 4)] if other else []
            return {
                "results": [
                    *rows,
                    {
                        "id": 4,
                        "name": "Lycée Toulouse-Lautrec" if other else query,
                        "first_air_date": f"{actual}-01-01",
                    },
                ]
            }
        if "/season/" in path:
            return {
                "episodes": [
                    {"episode_number": n, "runtime": 45 if title == "Kim Kong" else minutes[0]}
                    for n in range(1, counts[int(path.split("/")[-1]) - 1] + 1)
                ]
            }
        key = int(path.split("/")[1])
        return {
            "id": key,
            "alternative_titles": {"results": [{"title": query}] if key == 4 else []},
            "seasons": [{"season_number": i, "episode_count": c} for i, c in enumerate(counts, 1)],
        }

    tmdb.get = AsyncMock(side_effect=get)
    assert (
        await identify_series(
            tmdb, title, "en-US", year, files, {k: v * 60 for k, v in zip(files, minutes, strict=True)}
        )
        == "4"
    )


def regular(identifier, counts):
    result = MetadataProposal(
        "series", {"provider_ids": {"tmdb": str(identifier)}}, hierarchy_complete=True, order_confirmed=True
    )
    for s, count in enumerate(counts, 1):
        season = MetadataProposal("season", {"season_number": s})
        for n in range(1, count + 1):
            season.children.append(
                MetadataProposal("episode", {"episode_number": n, "provider_ids": {"tmdb": str(100 * s + n)}})
            )
        result.children.append(season)
    return result


@pytest.mark.parametrize(
    "title,identifier,local,standard,alternate",
    [
        ("Money Heist", 71446, [13, 9, 8, 8, 10], [15, 16, 10], [13, 9, 8, 8, 10]),
        ("Lost", 4607, [24, 24, 23, 14, 17, 18], [24, 24, 23, 13, 17], [25, 24, 23, 14, 17, 18]),
        ("Paris Police 1900", 93911, [8, 0, 6], [8], []),
        ("La Flamme", 94626, [9, 9], [9], []),
        ("One Step Forward", 6798, [20, 21, 21, 25, 21, 22], [13, 14, 13, 16, 14, 14], []),
        ("This Is England", 33933, [4, 3, 4], [4], []),
    ],
)
async def test_local_orders(title, identifier, local, standard, alternate):
    tmdb = TMDB(AsyncMock())
    files = positions(title, local)
    if title == "Lost":
        files[6, 18] = files[6, 17]
    proposal = regular(identifier, standard)

    def get(path, **params):
        if path.endswith("episode_groups"):
            return {"results": [{"id": "a"}, {"id": "b"}] if alternate else []}
        return {
            "groups": [
                {
                    "order": s,
                    "episodes": [
                        {
                            "id": 100 * s + n + (10000 if title == "Money Heist" else 0),
                            "show_id": identifier,
                            "order": n - 1,
                            "name": f"Episode {n}",
                        }
                        for n in range(1, count + 1)
                    ],
                }
                for s, count in enumerate(alternate, 1)
            ]
        }

    tmdb.get = AsyncMock(side_effect=get)
    await arrange(tmdb, proposal, "fr-FR", files, [])
    if alternate:
        assert proposal.episode_order == "alternate"
        assert proposal.hierarchy_complete and not proposal.issue
        assert [len(s.children) for s in proposal.children] == local
        assert proposal.children[-1].children[-1].fields["episode_number"] == local[-1]
    else:
        assert not proposal.children and proposal.issue == "numbering"
        item = MediaItem(kind="series", title=title, revision=1)
        values = merge_proposal(item, proposal)
        assert values["provider_ids"] == {"tmdb": str(identifier)}
        assert values["provider_data"]["match_issue"] == "numbering"
        assert not values["hierarchy_complete"]


async def test_monster_manual_season_mapping():
    tmdb = TMDB(AsyncMock())
    proposal = MetadataProposal("series")
    counts = [10, 9, 8]
    mapping = [{"local": s, "tmdb": str(i), "season": 1} for s, i in enumerate([113988, 225634, 286801], 1)]
    tmdb.get = AsyncMock(
        side_effect=[
            {
                "id": s,
                "season_number": 1,
                "episodes": [
                    {"season_number": 1, "episode_number": n, "id": 100 * s + n, "show_id": int(m["tmdb"])}
                    for n in range(1, counts[s - 1] + 1)
                ],
            }
            for s, m in enumerate(mapping, 1)
        ]
    )
    await arrange(tmdb, proposal, "fr-FR", positions("Monster", counts), mapping)
    assert proposal.hierarchy_complete
    assert [s.children[0].fields["season_number"] for s in proposal.children] == [1, 2, 3]


@pytest.mark.parametrize("locked", [True, False])
def test_legacy_label_preserves_discovery_and_locks(locked):
    title = "Dancing with the Stars [FR"
    data = {"discovery": {"title": title}, "directory": "/shows/Dancing with the Stars [FR] (2011)"}
    item = MediaItem(
        kind="series", title=title, revision=3, provider_data=data, locked_fields=["title"] if locked else []
    )
    _diagnose(item, "No confirmed series for this country")
    assert item.title == (title if locked else "Dancing with the Stars (FR)")
    assert item.provider_data["discovery"]["title"] == title
    assert item.provider_data["match_issue"] == "country"


async def test_radarr_exact_folder_cache_and_id_conflict(tmp_path, monkeypatch):
    monkeypatch.setenv("FERELIX_METADATA_DIR", str(tmp_path))
    config = managers.Credentials.model_validate({
        "url": "http://radarr:7878",
        "api_key": "test",
        "local_root": "/movies",
        "remote_root": "/video",
    })
    managers.configure("radarr", config)
    calls = []

    def download(manager, config):
        calls.append(manager)
        return [{"path": "/video/Matrix", "tmdbId": 603, "imdbId": "tt0133093"}]

    monkeypatch.setattr(managers, "_download", download)

    async def lookup(name):
        return await managers.lookup("movie", Path("/movies") / name, ["/movies"])

    assert await lookup("Matrix.mkv") == {}
    assert await lookup("Matrix Reloaded/file.mkv") == {}
    ids = await lookup("Matrix/movie.mkv")
    assert ids == {"tmdb": "603", "imdb": "tt0133093"}
    assert calls == ["radarr"]
    tmdb = TMDB(AsyncMock())
    tmdb.find_imdb = AsyncMock(return_value="604")
    with pytest.raises(IdentificationRequired):
        await managers.resolve(tmdb, ids, "movie", "fr-FR")
    managers.configure("radarr", None)
    assert not await lookup("Matrix/movie.mkv")


async def test_conflicting_episode_groups_preserve_local_positions():
    tmdb = TMDB(AsyncMock())
    proposal = regular(1, [1])

    def group(offset):
        return {"groups": [{"order": 1, "episodes": [{"show_id": 1, "id": n + offset, "order": n} for n in range(2)]}]}

    tmdb.get = AsyncMock(side_effect=[{"results": [{"id": "a"}, {"id": "b"}]}, group(100), group(200)])
    await arrange(tmdb, proposal, "fr-FR", positions("Title", [2]), [])
    assert proposal.issue == "numbering" and not proposal.children


@pytest.mark.parametrize("ambiguous", [False, True])
async def test_alternate_catalogue_includes_missing_seasons(ambiguous):
    tmdb = TMDB(AsyncMock())
    proposal = regular(42, [1])

    def group(last):
        return {
            "groups": [
                {"order": 1, "episodes": [{"order": i, "id": i + 1, "show_id": 42} for i in range(2)]},
                {"order": 2, "episodes": [{"order": 0, "id": last, "show_id": 42}]},
            ]
        }

    tmdb.get = AsyncMock(side_effect=[{"results": [{"id": "a"}, {"id": "b"}]}, group(3), group(4 if ambiguous else 3)])
    await arrange(tmdb, proposal, "fr-FR", positions("Show", [2]), [])
    assert proposal.hierarchy_complete is not ambiguous
    if ambiguous:
        assert proposal.issue == "numbering" and len(proposal.children) == 1
    else:
        assert proposal.children[1].fields["season_number"] == 2
        assert proposal.children[1].children[0].fields["provider_ids"]["tmdb"] == "3"
