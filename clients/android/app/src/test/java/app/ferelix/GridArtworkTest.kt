package app.ferelix

import org.junit.Assert.*
import org.junit.Test

class GridArtworkTest {
    @Test
    fun onlyHeldKeysArePacedAndChangingDirectionIsImmediate() {
        val gate = GridRepeats()
        assertFalse(gate.consume(20, 0, 0))
        assertFalse(gate.consume(20, 1, 400))
        assertTrue(gate.consume(20, 2, 450))
        assertTrue(gate.consume(20, 3, 500))
        assertFalse(gate.consume(20, 4, 600))
        assertFalse(gate.consume(19, 1, 610))
        assertFalse(gate.consume(19, 0, 620))
    }

    @Test
    fun onlySmallLocalPostersOptIntoTheCardCache() {
        val path = "/api/v1/items/123/images/poster?v=a"
        val movie = json("poster_url" to path)
        assertEquals("$path&card=true", movie.cardPath(movie.posterInfo(), 300))
        assertEquals(path, movie.cardPath(movie.posterInfo(), 301))
        val episode = json("kind" to "episode", "poster_url" to path)
        assertEquals(path, episode.cardPath(episode.posterInfo(), 250))
        for (src in
            listOf(
                "https://image.tmdb.org/t/p/w342/demo.jpg",
                "/api/v1/items/12/images/still?v=b",
                "",
            )) {
            val card = json("poster_url" to src)
            assertEquals(src, card.cardPath(card.posterInfo(), 200))
        }
    }

    @Test
    fun resumeUsesTheSeriesVariantWithoutChangingTheEpisodeIdentity() {
        val src = "/api/v1/items/19/images/poster?v=new"
        val card =
            json(
                "id" to 51,
                "kind" to "episode",
                "series_preview" to json("title" to "Show", "poster_url" to src),
            )
        assertEquals("$src&card=true", card.cardPath(card.posterInfo(), 250))
        assertEquals("item/51", card.destination())
    }

    @Test
    fun loadsVisiblePostersFirstAndPrioritizesTravelDirection() {
        val visible = (18..29).toList()
        assertEquals(visible + (30..41) + (17 downTo 12), gridWindow(18, 29, 1000, false, columns = 6))
        assertEquals(visible + (17 downTo 6) + (30..35), gridWindow(18, 29, 1000, true, columns = 6))
    }

    @Test
    fun neverPrefetchesOutsideTheLibraryOrThroughAWholeAlphabetJump() {
        assertEquals((0..20).toList(), gridWindow(0, 6, 8000, false, columns = 7))
        assertEquals((0..17).toList(), gridWindow(0, 5, 8000, false, columns = 6))
        assertEquals((72..74) + (71 downTo 60), gridWindow(72, 74, 75, true, columns = 6))
        assertEquals(listOf(0), gridWindow(0, 0, 1, true, columns = 6))
        assertTrue(gridWindow(100, 105, 50, false, columns = 6).isEmpty())
    }
}
