package com.ferelix.tv

import kotlinx.serialization.json.JsonArray
import org.junit.Assert.*
import org.junit.Test

class CatalogueTest {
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
}
