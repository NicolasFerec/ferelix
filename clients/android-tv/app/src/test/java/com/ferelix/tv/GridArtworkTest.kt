package com.ferelix.tv

import org.junit.Assert.*
import org.junit.Test

class GridArtworkTest {
    @Test
    fun loadsVisiblePostersFirstAndPrioritizesTravelDirection() {
        val visible = (18..29).toList()
        assertEquals(visible + (30..41) + (17 downTo 12), gridWindow(18, 29, 1000, false))
        assertEquals(visible + (17 downTo 6) + (30..35), gridWindow(18, 29, 1000, true))
    }

    @Test
    fun neverPrefetchesOutsideTheLibraryOrThroughAWholeAlphabetJump() {
        assertEquals((0..17).toList(), gridWindow(0, 5, 8000, false))
        assertEquals((72..74) + (71 downTo 60), gridWindow(72, 74, 75, true))
        assertEquals(listOf(0), gridWindow(0, 0, 1, true))
        assertTrue(gridWindow(100, 105, 50, false).isEmpty())
    }
}
