package app.ferelix

import android.content.res.Configuration
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Test

class MobileTest {
    @Test
    fun tvDetectionIgnoresNightModeAndScreenSize() {
        assertTrue(
            isTelevision(Configuration.UI_MODE_TYPE_TELEVISION or Configuration.UI_MODE_NIGHT_YES)
        )
        assertFalse(
            isTelevision(Configuration.UI_MODE_TYPE_NORMAL or Configuration.UI_MODE_NIGHT_YES)
        )
        assertEquals(7, columnsForWidth(400, false))
    }

    @Test
    fun touchGridAdaptsToRotationAndSplitScreen() {
        assertEquals(2, columnsForWidth(300, true))
        assertEquals(3, columnsForWidth(411, true))
        assertEquals(7, columnsForWidth(900, true))
        assertEquals(8, columnsForWidth(1400, true))
    }

    @Test
    fun phoneShelvesAndGridsFitTheSamePostersWithOrWithoutTheAlphabet() {
        for ((width, count) in listOf(320 to 2, 360 to 3, 392 to 3, 430 to 3, 512 to 4, 640 to 5)) {
            val layout = PhonePosters(width.dp)
            assertEquals(count, layout.columns)
            for (indexed in listOf(false, true)) {
                val margins = layout.start(indexed) + layout.end(indexed)
                val rail = if (indexed) LibraryGridMetrics.indexWidth else 0.dp
                val used = margins + rail + layout.cardWidth * count + PhonePosters.gap * (count - 1)
                assertEquals(width.toFloat(), used.value, 0.001f)
            }
        }
        assertEquals(110.dp, PhonePosters(392.dp).cardWidth - 6.dp)
    }

    @Test
    fun shelvesMatchAlphabeticalLibraryCellsOnTabletsAndTv() {
        fun width(window: Int, touch: Boolean, inset: Int = 0) =
            LibraryGridMetrics.cardWidth((window - inset).dp, touch, columnsForWidth(window, touch))

        assertEquals(108.dp, width(900, true, 12))
        assertEquals(808f / 7, width(960, false).value, 0.001f)
    }

    @Test
    fun doubleTapSeeksTenSecondsBySide() {
        assertEquals(-10000L, tapSeek(100f, 1080))
        assertEquals(10000L, tapSeek(600f, 1080))
    }
}
