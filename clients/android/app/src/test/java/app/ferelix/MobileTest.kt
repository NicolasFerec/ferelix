package app.ferelix

import android.content.res.Configuration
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
        assertEquals(GRID_COLUMNS, columnsForWidth(400, false))
    }

    @Test
    fun touchGridAdaptsToRotationAndSplitScreen() {
        assertEquals(2, columnsForWidth(300, true))
        assertEquals(3, columnsForWidth(411, true))
        assertEquals(7, columnsForWidth(900, true))
        assertEquals(8, columnsForWidth(1400, true))
    }

    @Test
    fun doubleTapSeeksTenSecondsBySide() {
        assertEquals(-10000L, tapSeek(100f, 1080))
        assertEquals(10000L, tapSeek(600f, 1080))
    }
}
