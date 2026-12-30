package app.ferelix

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.*
import org.junit.Assert.*
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class PlayerSeekingTest {
    @Test
    fun sixPressesCommitOneJumpEvenWhilePlaybackClockAdvances() = runTest {
        val commits = mutableListOf<Long>()
        val burst = SeekBurst(this) { commits.add(it) }
        repeat(6) {
            assertEquals((it + 1) * 10000L, burst.step(5000L + it * 100, 120000, 10000))
            advanceTimeBy(100)
        }
        assertEquals(65000L, burst.target)
        assertTrue(commits.isEmpty())
        advanceTimeBy(151)
        assertEquals(listOf(65000L), commits)
        assertNull(burst.target)
    }

    @Test
    fun holdingTheRemoteWaitsForReleaseEvenAcrossTheFirstRepeatDelay() = runTest {
        val commits = mutableListOf<Long>()
        val burst = SeekBurst(this) { commits.add(it) }
        burst.step(0, 120000, 10000, keyDown = true)
        advanceTimeBy(500)
        burst.step(500, 120000, 10000, keyDown = true)
        assertTrue(commits.isEmpty())
        burst.release()
        advanceTimeBy(251)
        assertEquals(listOf(20000L), commits)
        advanceUntilIdle()
        assertEquals(1, commits.size)
    }

    @Test
    fun directionChangesBoundsAndCancellation() = runTest {
        val commits = mutableListOf<Long>()
        val burst = SeekBurst(this) { commits.add(it) }
        assertEquals(10000L, burst.step(5000, 30000, 10000))
        assertEquals(0L, burst.step(5100, 30000, -10000))
        advanceUntilIdle()
        assertTrue(commits.isEmpty())
        assertEquals(-5000L, burst.step(5000, 30000, -10000))
        advanceUntilIdle()
        assertEquals(listOf(0L), commits)
        assertEquals(4500L, burst.step(25000, 30000, 10000))
        burst.cancel()
        advanceUntilIdle()
        assertNull(burst.target)
        assertEquals(listOf(0L), commits)
    }

    @Test
    fun rewindsStayWithinTheCurrentEncoderTimeline() {
        assertTrue(localHlsRewind(90_000, 120_000, 90_000))
        assertTrue(localHlsRewind(110_000, 120_000, 90_000))
        assertFalse(localHlsRewind(89_999, 100_000, 90_000))
        assertFalse(localHlsRewind(89_999, 120_000, 0))
        assertFalse(localHlsRewind(125_000, 120_000, 90_000))
    }

    @Test
    fun budgetScalesWithHeapAndCapsLargeDevices() {
        val mib = 1024 * 1024
        assertEquals(32 * mib, bufferBudgetBytes(128L * mib, true))
        assertEquals(48 * mib, bufferBudgetBytes(256L * mib, true))
        assertEquals(64 * mib, bufferBudgetBytes(192L * mib, false))
        assertEquals(192 * mib, bufferBudgetBytes(1024L * mib, false))
    }

    @Test
    fun highBitrateHistoryCannotConsumeTheMiBoxForwardBudget() {
        val budget = bufferBudgetBytes(160L * 1024 * 1024, false)
        assertEquals(0, ramRewindMs(budget, 32e6))
        assertEquals(0, ramRewindMs(budget, 0.0))
        assertEquals(30_000, ramRewindMs(budget, 4e6))
        assertEquals(0, ramRewindMs(bufferBudgetBytes(128L * 1024 * 1024, true), 4e6))
    }

    @Test
    fun diskHistoryLeavesFreeSpaceOnSmallDevices() {
        val mib = 1024L * 1024
        assertEquals(0L, rewindCapacity(300 * mib))
        assertEquals(100 * mib, rewindCapacity(500 * mib))
        assertEquals(384 * mib, rewindCapacity(8000 * mib))
    }
}
