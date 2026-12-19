package app.ferelix

import android.content.res.Configuration
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

class MobileControlsTest {
    @get:Rule val rule = createComposeRule()
    private val context = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun touchPlaybackDistinguishesSingleTapAndBothSeekDirections() {
        var taps = 0
        val jumps = mutableListOf<Long>()
        rule.setContent {
            TouchPlaybackSurface(
                Modifier.size(240.dp).testTag("video"),
                { taps++ },
                { jumps.add(it) },
            )
        }
        val video = rule.onNodeWithTag("video")
        video.performTouchInput { click() }
        rule.mainClock.advanceTimeBy(600)
        video.performTouchInput { doubleClick(Offset(width * .25f, centerY)) }
        video.performTouchInput { doubleClick(Offset(width * .75f, centerY)) }
        rule.runOnIdle {
            assertEquals(1, taps)
            assertEquals(listOf(-10000L, 10000L), jumps)
        }
    }

    @Test
    fun phoneTabsOpenLibraryAndSearch() {
        var route = ""
        val config =
            Configuration(context.resources.configuration).apply {
                uiMode = Configuration.UI_MODE_TYPE_NORMAL
                screenWidthDp = 360
            }
        val library = json("name" to "Cinema", "id" to 7, "library_type" to "movie")
        rule.setContent {
            CompositionLocalProvider(LocalConfiguration provides config) {
                Box(Modifier.size(360.dp, 340.dp)) {
                    CatalogueLayout(listOf(library), "home", { route = it }) {}
                }
            }
        }
        rule.onNodeWithText(context.getString(R.string.library)).performTouchInput { click() }
        rule.onNodeWithText("Cinema").performClick()
        rule.runOnIdle { assertEquals("library/7/movie", route) }
        rule.onNodeWithText(context.getString(R.string.search)).performTouchInput { click() }
        rule.runOnIdle { assertEquals("search", route) }
    }
}
