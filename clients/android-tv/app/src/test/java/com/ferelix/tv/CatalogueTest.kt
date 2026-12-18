package com.ferelix.tv

import kotlinx.serialization.json.JsonArray
import org.junit.Assert.*
import org.junit.Test

class CatalogueTest {
    @Test
    fun minutesLeftUseEpisodeBoundsAndRoundUp() {
        assertEquals(45, remainingMinutes(json("duration_seconds" to 6000, "remaining_seconds" to 2690)))
        assertEquals(1, remainingMinutes(json("duration_seconds" to 120, "position_seconds" to 61)))
        assertEquals(0, remainingMinutes(json("duration_seconds" to 120, "position_seconds" to 121)))
    }

    @Test
    fun cardReleaseDateMatchesWebLocale() {
        assertEquals("6 déc. 2017", releaseDate("2017-12-06", java.util.Locale.FRANCE))
        assertEquals("Dec 6, 2017", releaseDate("2017-12-06", java.util.Locale.US))
        assertEquals("", releaseDate("", java.util.Locale.FRANCE))
    }

    @Test
    fun resumeShowsSeriesArtworkAndNameWhileKeepingEpisodeIdentity() {
        val episode =
            json(
                "kind" to "episode",
                "id" to 7,
                "title" to "Pilot",
                "episode_number" to 1,
                "poster_url" to "/still",
                "series_preview" to json("title" to "Happy!", "poster_url" to "/poster"),
            )
        assertEquals(PosterInfo("Happy!", "/poster", false), episode.posterInfo())
        assertEquals(7, episode.int("id"))
    }

    @Test
    fun regularEpisodesKeepTheirStillAndMoviesStayPortrait() {
        val episode =
            json(
                "kind" to "episode",
                "title" to "Pilot",
                "episode_number" to 1,
                "poster_url" to "/still",
            )
        assertEquals(PosterInfo("Pilot", "/still", true), episode.posterInfo())
        val movie = json("kind" to "movie", "title" to "Matrix", "poster_url" to "/film")
        assertEquals(PosterInfo("Matrix", "/film", false), movie.posterInfo())
    }

    @Test
    fun castGroupsRolesAndSeparatesDirectors() {
        val item =
            json(
                "credits" to
                    JsonArray(
                        listOf(
                            json("id" to 4, "name" to "A", "group" to "cast", "role" to "One"),
                            json(
                                "id" to 4,
                                "name" to "A",
                                "department" to "Acting",
                                "character" to "Two",
                                "portrait_url" to "/api/v1/items/3/portraits/a",
                            ),
                            json("name" to "B", "group" to "director", "role" to "Director"),
                            json("name" to "C", "department" to "Production", "job" to "Producer"),
                        )
                    )
            )
        assertEquals(listOf(Actor("A", "One · Two", "/api/v1/items/3/portraits/a")), item.cast())
        assertEquals(listOf("B"), item.directors())
    }

    @Test
    fun watchlistUsesTheCorrectIdentity() {
        val film = json("kind" to "movie", "playable_file_id" to 42, "id" to 7)
        assertEquals("users/me/watchlist/42", film.watchlistPath(false))
        assertEquals("users/me/watchlist/7", json("id" to 7).watchlistPath(true))
        assertEquals(
            "users/me/followed/movie/100",
            json("kind" to "movie", "followed_tmdb_id" to 100, "playable_file_id" to 42)
                .watchlistPath(false),
        )
        assertEquals(
            "users/me/followed/series/64",
            json("kind" to "series", "provider_ids" to json("tmdb" to "64")).watchlistPath(false),
        )
        assertNull(json("kind" to "season", "id" to 32).watchlistPath(false))
    }

    @Test
    fun seasonBrowsingKeepsTheResumeFileAndPosition() {
        val series = json("id" to 100, "kind" to "series", "episode_layout" to "seasons")
        val seasons = listOf(0, 1, 2).map { json("id" to 10 + it, "season_number" to it) }
        val episode =
            json(
                "id" to 23,
                "title" to "Pilot",
                "parent_id" to 12,
                "season_number" to 2,
                "episode_number" to 1,
                "playable_file_id" to 78,
            )
        val next = json("status" to "ready", "item" to episode, "position_seconds" to 15.75)
        assertEquals(11, series.seasonFor(seasons, null, null))
        assertEquals(12, series.seasonFor(seasons, null, episode))
        assertEquals(11, series.seasonFor(seasons, 11, episode))
        assertEquals(DetailPlayback(episode, 78, 15750), series.playbackTarget(next))
        assertEquals("S2 · E1 · Pilot", series.playbackTarget(next)!!.item.episodeTitle())
    }

    @Test
    fun collectionPlaysTheChosenMovieOnlyWhenReady() {
        val collection = json("kind" to "collection", "watched_member_count" to 1)
        val movie = json("id" to 9, "kind" to "movie", "title" to "Movie", "playable_file_id" to 20)
        val next = json("status" to "ready", "item" to movie)
        assertEquals(DetailPlayback(movie, 20, 0), collection.playbackTarget(next))
        assertEquals("Movie", movie.episodeTitle())
        assertEquals(R.string.continue_next, collection.playLabel(false))
        assertEquals(R.string.continue_play, collection.playLabel(true))
        for (status in listOf("complete", "upcoming", "missing", "unknown_order")) {
            assertNull(
                collection.playbackTarget(
                    json("status" to status, "item" to movie, "media_file_id" to 20)
                )
            )
        }
    }
}
