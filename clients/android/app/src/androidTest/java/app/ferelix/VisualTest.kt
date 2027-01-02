package app.ferelix

import android.graphics.Bitmap
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.input.key.Key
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

@OptIn(ExperimentalTestApi::class)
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
        val media = runBlocking { api.get("media/9") }
        val source = runBlocking { api.get("playback-info/9").list("MediaSources").single() }
        val detail = runBlocking { api.get("items/9") }
        var screen by mutableStateOf("")
        lateinit var nav: NavHostController
        lateinit var focus: androidx.compose.ui.focus.FocusManager
        rule.setContent {
            nav = rememberNavController()
            focus = androidx.compose.ui.platform.LocalFocusManager.current
            FerelixTheme {
                val window = if (mobile()) Modifier.safeDrawingPadding() else Modifier
                Box(window.fillMaxSize().testTag("frame")) {
                    if (screen == "login") {
                        val server = "https://media.example.org"
                        PasswordLogin(server, {}, {}, {}) {
                            PairingPanel(server, "12345678", false, false) {}
                        }
                    } else if (screen == "controls") {
                        val playback = remember {
                            createPlayback(api, Options(context), 9, 9, 1197000L, source.int("AudioStreamIndex")!!, source.int("SubtitleStreamIndex")!!, 0, true).apply {
                                plan = source
                                file = media
                                paused = true
                            }
                        }
                        DisposableEffect(playback) { onDispose { playback.discard() } }
                        PlayerHeading(detail, playback.file)
                        PlaybackControls(
                            playback, 427500L, true, null,
                            onScrub = {}, onAction = {}, onHeight = {}, onMenuHeight = {},
                            indicate = {}, next = {}, report = {}, toggleInfo = {},
                        )
                    } else if (screen == "player") NextEpisodeScreen(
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
                "settings" to context.getString(R.string.preferred_audio),
                "movie" to "Night Crossing",
                "series" to "Tidal Lines",
                "search" to "Midnight City",
                "player" to "The Last Beacon",
                "controls" to "Low Water",
                "login" to "1234 5678",
            )) {
                rule.runOnIdle {
                    when (name) {
                        "movie" -> nav.navigate("item/1")
                        "series" -> nav.navigate("item/2")
                        "search" -> nav.navigate("search")
                        "player", "controls", "login" -> screen = name
                    }
                }
                if (name == "settings") {
                    val badge = context.resources.getQuantityString(R.plurals.watchlist_arrivals, 1, 1)
                    rule.onNodeWithContentDescription(badge).assertIsDisplayed()
                    rule.onNodeWithContentDescription(context.getString(R.string.account_menu)).performClick()
                    rule.onNodeWithText(context.getString(R.string.settings)).performClick()
                    val preferences = rule.onNodeWithText(context.getString(R.string.playback_settings))
                    if (profile == "tv") preferences.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
                    else preferences.performTouchInput { click() }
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
                if (name == "controls") {
                    rule.onNodeWithTag("track-flag-GB", useUnmergedTree = true).assertIsDisplayed()
                    rule.onNodeWithTag("track-flag-FR", useUnmergedTree = true).assertIsDisplayed()
                    rule.onNodeWithText(context.getString(R.string.original_quality), substring = true).assertIsDisplayed()
                    rule.onNodeWithText(context.getString(R.string.auto), substring = true).assertDoesNotExist()
                    rule.onNodeWithContentDescription("Stop", ignoreCase = true).assertDoesNotExist()
                    rule.onNodeWithText("Stop", ignoreCase = true).assertDoesNotExist()
                }
                // Wait for Coil decoding, focus transitions and the TV preview debounce.
                val frame = if (name == "settings") rule.onNode(isDialog()) else rule.onNodeWithTag("frame")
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
                if (name == "controls") {
                    val original = context.getString(R.string.original_quality)
                    for ((menu, selector) in listOf(
                        "audio" to hasAnyDescendant(hasTestTag("track-flag-GB")),
                        "subtitles" to hasAnyDescendant(hasTestTag("track-flag-FR")),
                        "quality" to hasAnyDescendant(hasText(original, substring = true)),
                    )) {
                        rule.onNode(hasClickAction() and selector, useUnmergedTree = true).performClick()
                        val popup = rule.onNode(isPopup())
                        popup.assertIsDisplayed()
                        val inside = hasAnyAncestor(isPopup())
                        if (menu == "quality") {
                            rule.onNode(inside and hasText(original, substring = true)).assertIsDisplayed()
                            rule.onNode(inside and hasText("720p")).assertIsDisplayed()
                        } else {
                            for (region in listOf("GB", "FR")) {
                                rule.onNode(inside and hasTestTag("track-flag-$region"), useUnmergedTree = true)
                                    .assertIsDisplayed()
                            }
                        }
                        if (profile == "tv") rule.waitUntil(5000) {
                            rule.onAllNodes(inside and isFocused()).fetchSemanticsNodes().isNotEmpty()
                        }
                        val bitmap = popup.captureToImage().asAndroidBitmap()
                        File(context.cacheDir, "controls-$menu.png").outputStream().use {
                            check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, it))
                        }
                        InstrumentationRegistry.getInstrumentation().sendKeyDownUpSync(android.view.KeyEvent.KEYCODE_BACK)
                        // Back is dispatched through Android before Compose removes the popup window.
                        rule.waitUntil(5000) { rule.onAllNodes(isPopup()).fetchSemanticsNodes().isEmpty() }
                    }
                }
                if (name == "settings") {
                    val audio = rule.onNodeWithText(context.getString(R.string.preferred_audio))
                    val toggle = rule.onNodeWithText(context.getString(R.string.autoplay_next))
                    val locale = context.resources.configuration.locales[0]
                    val languages = playbackLanguages(locale, false, "fr")
                    val next = languages[languages.indexOf("fr") + 1]
                    val nextLanguage = rule.onNodeWithText(java.util.Locale.forLanguageTag(next).getDisplayName(locale))
                    if (profile == "tv") {
                        audio.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
                        rule.onNode(isSelected() and isFocused()).performKeyInput { pressKey(Key.DirectionDown) }
                        nextLanguage.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
                    } else {
                        audio.performTouchInput { click() }
                        nextLanguage.performTouchInput { click() }
                    }
                    if (profile == "tv") {
                        audio.assertIsFocused().performKeyInput { repeat(4) { pressKey(Key.DirectionDown) } }
                        toggle.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
                    } else toggle.performTouchInput { click() }
                    toggle.assertIsOff()
                    rule.onNodeWithText(context.getString(R.string.save_changes)).performClick()
                    rule.waitUntil(5000) { rule.onAllNodesWithText(context.getString(R.string.close_settings)).fetchSemanticsNodes().isNotEmpty() }
                    val saved = runBlocking { api.playbackPreferences() }
                    check(!saved.autoplay && saved.audio == next && saved.subtitles == "fr-ca")
                    rule.onNodeWithText(context.getString(R.string.close_settings)).performClick()
                    // Opening a followed card acknowledges the provider ID, never the local movie ID.
                    val tile = rule.onAllNodes(hasText("Into the Valley") and hasClickAction()).onFirst()
                    tile.performScrollTo().performClick()
                    val badge = context.resources.getQuantityString(R.plurals.watchlist_arrivals, 1, 1)
                    rule.waitUntil(5000) { rule.onAllNodesWithContentDescription(badge).fetchSemanticsNodes().isEmpty() }
                    check(runBlocking { api.get("users/me/followed?limit=0") }.int("arrivals") == 0)
                }
            }
        } finally {
            runBlocking { api.forgetLocal() }
        }
    }
}
