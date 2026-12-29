package app.ferelix

import androidx.media3.common.C
import java.io.IOException
import org.junit.Assert.*
import org.junit.Test

class PlaybackRecoveryTest {
    @Test
    fun serverRestartKeepsRetryingInPlaceWithBoundedBackoff() {
        for (status in listOf(null, 408, 429, 502, 503, 504)) {
            assertEquals(500L, PlaybackLoadPolicy.retryDelay(status, 1, false))
            assertEquals(2000L, PlaybackLoadPolicy.retryDelay(status, 20, false))
            assertEquals(C.TIME_UNSET, PlaybackLoadPolicy.retryDelay(status, 33, false))
        }
    }

    @Test
    fun onlyKeepRetryingMissingSegmentsWhilePlayableSamplesRemain() {
        for (status in listOf(404, 410)) {
            assertEquals(1000L, PlaybackLoadPolicy.retryDelay(status, 1, true))
            assertEquals(C.TIME_UNSET, PlaybackLoadPolicy.retryDelay(status, 1, false))
        }
    }

    @Test
    fun authenticationAndConflictingGenerationsAreTerminal() {
        for (status in listOf(401, 403, 409)) {
            val cause = IOException(HttpFailure(status))
            assertEquals(status, cause.httpStatus())
            assertFalse(temporaryFailure(status))
            assertEquals(C.TIME_UNSET, PlaybackLoadPolicy.retryDelay(status, 1, true))
        }
    }
}
