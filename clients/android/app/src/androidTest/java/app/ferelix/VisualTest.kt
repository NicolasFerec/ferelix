package app.ferelix

import android.graphics.Bitmap
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.navigation.NavHostController
import androidx.navigation.compose.rememberNavController
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import kotlinx.coroutines.runBlocking
import org.junit.Assume.assumeTrue
import org.junit.Rule
import org.junit.Test

class VisualTest {
    @get:Rule val rule = createComposeRule()

    @Test
    fun catalogue() {
        // Only the isolated emulator runner supplies the fixture API.
        val profile = InstrumentationRegistry.getArguments().getString("visual")
        assumeTrue(profile != null)
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        check(isTelevision(context.resources.configuration.uiMode) == (profile == "tv"))
        val api = Api(context, "http://127.0.0.1:19876")
        val episode = runBlocking { api.get("items/2/continuation").obj("item")!! }
        var player by mutableStateOf(false)
        lateinit var nav: NavHostController
        lateinit var focus: androidx.compose.ui.focus.FocusManager
        rule.setContent {
            nav = rememberNavController()
            focus = androidx.compose.ui.platform.LocalFocusManager.current
            FerelixTheme {
                val window = if (mobile()) Modifier.safeDrawingPadding() else Modifier
                Box(window.fillMaxSize().testTag("frame")) {
                    if (player) NextEpisodeScreen(
                        episode, episode.obj("series_preview")!!.str("title"),
                        api.art(episode.str("poster_url")), 7, {}, {}
                    )
                    else CatalogueHost(api, nav, {}, {})
                }
            }
        }
        try {
            for ((name, title) in listOf(
                "home" to "Tidal Lines",
                "movie" to "Night Crossing",
                "series" to "Tidal Lines",
                "search" to "Midnight City",
                "player" to "The Last Beacon",
            )) {
                rule.runOnIdle {
                    when (name) {
                        "movie" -> nav.navigate("item/1")
                        "series" -> nav.navigate("item/2")
                        "search" -> nav.navigate("search")
                        "player" -> player = true
                    }
                }
                if (name == "search") {
                    rule.onNode(hasSetTextAction()).performTextInput("night")
                    if (profile == "phone") rule.runOnIdle { focus.clearFocus(force = true) }
                }
                rule.waitUntil(15000) {
                    rule.onAllNodesWithText(title, substring = true).fetchSemanticsNodes().isNotEmpty()
                }
                if (name == "search" && profile == "tv") {
                    rule.onNode(hasClickAction() and hasText("Night Crossing"))
                        .performSemanticsAction(androidx.compose.ui.semantics.SemanticsActions.RequestFocus)
                        .assertIsFocused()
                }
                // Wait for Coil decoding, focus transitions and the TV preview debounce.
                val frame = rule.onNodeWithTag("frame")
                var previous: Bitmap? = null
                var stable = 0
                rule.waitUntil(15000) {
                    Thread.sleep(300)
                    val current = frame.captureToImage().asAndroidBitmap()
                    stable = if (current.sameAs(previous)) stable + 1 else 0
                    previous = current
                    stable >= 3
                }
                File(context.cacheDir, "$name.png").outputStream().use {
                    check(previous!!.compress(Bitmap.CompressFormat.PNG, 100, it))
                }
            }
        } finally {
            runBlocking { api.forgetLocal() }
        }
    }
}
