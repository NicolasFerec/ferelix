package app.ferelix

import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test

class PreparedPlaybackTest {
    @Test
    fun aPreparedPlayerIsSilentAndCannotBeTakenBeforeItHasData() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        instrumentation.runOnMainSync {
            val api = Api(context, "http://127.0.0.1")
            val playback = createPlayback(api, Options(context), 1, 2, 0, -2, -2, 0, true)
            try {
                assertFalse(playback.player.playWhenReady)
                assertFalse(WarmPlayback(playback, -2, -2).matches(1, 2, 0, -2, -2))
                assertNull(playback.reportSession)
            } finally {
                playback.discard()
            }
        }
    }
}
