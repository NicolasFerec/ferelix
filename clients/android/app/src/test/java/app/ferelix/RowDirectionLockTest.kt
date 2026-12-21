package app.ferelix

import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.unit.Velocity
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

class RowDirectionLockTest {
    private val lock = RowDirectionLock(12f)

    private fun drag(x: Float, y: Float, leftover: Float = 0f) =
        lock.onPostScroll(Offset(x, 0f), Offset(leftover, y), NestedScrollSource.UserInput)

    @Test
    fun requiresActualTravelAndHorizontalDominanceInEitherDirection() {
        for (sign in listOf(-1f, 1f)) {
            lock.reset()
            assertEquals(Offset.Zero, drag(11f * sign, 1f))
            assertEquals(Offset.Zero, drag(sign, 8f))
            assertEquals(Offset(0f, 1f), drag(3f * sign, 1f))
            assertEquals(Offset(0f, -80f), drag(0f, -80f))
        }
    }

    @Test
    fun edgeAndShortHorizontalJitterLeavePageFree() {
        assertEquals(Offset.Zero, drag(0f, -1f, 200f))
        assertEquals(Offset.Zero, drag(-9f, -2f))
        assertEquals(Offset.Zero, drag(9f, -2f))
        assertEquals(Offset.Zero, drag(0f, -80f))
    }

    @Test
    fun blocksOnlyVerticalMomentumAndResetsAfterRelease() = runTest {
        drag(-15f, 0f)
        assertEquals(Velocity(0f, 700f), lock.onPreFling(Velocity(-300f, 700f)))
        assertEquals(Offset.Zero, drag(0f, 50f))
        assertEquals(Velocity.Zero, lock.onPreFling(Velocity(0f, 700f)))
    }
}
