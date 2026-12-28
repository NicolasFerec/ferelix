package app.ferelix

import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.async
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test

class PreviewCacheTest {
    private fun movie(id: Int) = json("id" to id, "kind" to "movie")

    @Test
    fun neighborsFollowTheLastPosterInEachShelfAndStopAtTheEdges() {
        val shelves = (0..2).map {
            ShelfData("s$it", "Films", (1..3).map { n -> movie(it * 3 + n) })
        }
        val routes = mapOf("s0" to "item/3", "s1" to "item/5", "s2" to "item/8")
        assertEquals(listOf(2, 8, 4, 6, 3).map(::movie), previewNeighbors(shelves, 1, routes))
        assertEquals(listOf(6, 2, 5).map(::movie), previewNeighbors(shelves, 0, routes))
        assertEquals(listOf(4, 2).map(::movie), previewNeighbors(shelves, 0, emptyMap()))
        assertEquals(listOf(2, 8, 4, 6).map(::movie), previewNeighbors(shelves, 1, mapOf("s1" to "item/5")))
        assertEquals(listOf(6, 9, 5).map(::movie), previewNeighbors(shelves, 2, routes + ("s2" to MORE_CARD)))
    }

    @Test
    fun revisitingASettledPosterSharesTheInFlightLoadThenUsesTheCache() = runTest {
        val gate = CompletableDeferred<Unit>()
        var calls = 0
        val history = PreviewHistory(1, "fr")
        val cache = PreviewRequests(this, history) {
            calls++
            gate.await()
            json("overview" to it)
        }
        val background = async { cache.prefetch(movie(1)) }
        val visible = async { cache.load(movie(1)) }
        testScheduler.runCurrent()
        assertEquals(1, calls)
        gate.complete(Unit)
        assertEquals(background.await(), visible.await())
        val restored = PreviewRequests(this, history) { error("Repeated request") }
        assertEquals("item/1", restored.load(movie(1))?.str("overview"))
    }

    @Test
    fun leavingTheNeighborhoodCancelsObsoleteLoadsButKeepsTheNewSelection() = runTest {
        val gate = CompletableDeferred<Unit>()
        val cache = PreviewRequests(this, PreviewHistory(1, "fr")) {
            gate.await()
            json("overview" to it)
        }
        val old = async { cache.prefetch(movie(1)) }
        val next = async { cache.prefetch(movie(2)) }
        testScheduler.runCurrent()
        cache.keepOnly(setOf("item/2"))
        gate.complete(Unit)
        assertEquals("item/2", next.await()?.str("overview"))
        assertTrue(old.isCancelled)
        assertNull(cache.cached(movie(1)))
    }

    @Test
    fun failedLoadsAreRetriedAndOnlyTheLeastRecentlyUsedPosterIsEvicted() = runTest {
        var calls = 0
        val cache = PreviewRequests(this, PreviewHistory(1, "fr", capacity = 2)) {
            if (++calls == 1) error("Offline")
            json("overview" to it)
        }
        assertNull(cache.prefetch(movie(1)))
        assertNotNull(cache.load(movie(1)))
        cache.load(movie(2))
        cache.load(movie(1))
        cache.load(movie(3))
        assertNull(cache.cached(movie(2)))
        assertNotNull(cache.cached(movie(1)))
        assertEquals(4, calls)
    }
}
