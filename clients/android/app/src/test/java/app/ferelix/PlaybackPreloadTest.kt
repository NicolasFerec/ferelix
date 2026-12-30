package app.ferelix

import org.junit.Assert.*
import org.junit.Test

class PlaybackPreloadTest {
    @Test
    fun preparesNearCreditsAndNearTheEnd() {
        assertFalse(preloadWindow(0, 0, null))
        assertFalse(preloadWindow(1000, 300000, 90000))
        assertTrue(preloadWindow(30000, 300000, 90000))
        assertFalse(preloadWindow(150000, 300000, 90000))
        assertTrue(preloadWindow(240000, 300000, null))
    }
}
