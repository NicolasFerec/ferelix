package app.ferelix

import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test

class DetailArtworkTest {
    @Test
    fun detailPreviewMatchesOnlyTheCurrentAccountsCurrentCard() {
        val path = "/api/v1/items/42/images/poster?v=a"
        val movie = json("poster_url" to path)
        val card = artworkKey("account", movie.cardPath(movie.posterInfo(), 200))
        assertEquals(artworkKey("account", path) + "&card=true", card)
        assertNotEquals(card, artworkKey("other", "$path&card=true"))
        assertNotEquals(card, artworkKey("account", "${path}b&card=true"))
        assertNull(artworkKey("account", path.substringBefore('?')))
        assertNull(artworkKey("account", "https://example.com/image?v=a"))
    }

    @Test
    fun missingOrFinishedImagesDoNotDelayPortraits() {
        val poster = ArtworkLoad(true)
        val backdrop = ArtworkLoad(false)
        assertFalse(backdrop.pending)
        assertTrue(poster.pending)
        poster.finish()
        assertFalse(poster.pending || backdrop.pending)
    }

    @Test
    fun stalledBackdropReleasesPortraitsWithoutAffectingAnotherDetail() = runTest {
        val poster = ArtworkLoad(true)
        val backdrop = ArtworkLoad(true)
        val next = ArtworkLoad(true)
        val timeout = launch { releaseStalledArtwork(poster, backdrop) }
        poster.finish()
        delay(1199)
        assertTrue(backdrop.pending)
        timeout.join()
        assertFalse(backdrop.pending)
        assertTrue(next.pending)
    }
}
