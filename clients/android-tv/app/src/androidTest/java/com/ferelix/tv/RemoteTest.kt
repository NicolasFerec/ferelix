package com.ferelix.tv

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import androidx.test.ext.junit.runners.AndroidJUnit4
import kotlinx.serialization.json.JsonArray
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@OptIn(ExperimentalTestApi::class)
@RunWith(AndroidJUnit4::class)
class RemoteTest {
    @get:Rule val rule = createComposeRule()

    @Test
    fun focusBorderEndsAboveWhitePosterCaption() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val api = Api(context, "http://127.0.0.1")
        val item = json("id" to 1, "title" to "Matrix", "kind" to "movie", "year" to 1999)
        rule.setContent { Shelf(api, "", listOf(item), focusFirst = true) {} }
        val tile = rule.onNode(hasClickAction() and hasText("1999")).assertIsFocused()
        val pixels = tile.captureToImage().toPixelMap()
        // The lower edge spans the poster above the title.
        val bottomEdge =
            (pixels.height - 1 downTo 0).first { y ->
                (0 until pixels.width).count { x -> pixels[x, y] == Highlight } > pixels.width * .8f
            }
        val titles = rule.onAllNodesWithText("Matrix", useUnmergedTree = true)
        val caption = titles.fetchSemanticsNodes().maxBy { it.boundsInRoot.top }
        org.junit.Assert.assertTrue(
            bottomEdge + tile.fetchSemanticsNode().boundsInRoot.top < caption.boundsInRoot.top
        )
        val layouts = mutableListOf<TextLayoutResult>()
        rule.runOnIdle {
            caption.config[SemanticsActions.GetTextLayoutResult].action!!.invoke(layouts)
        }
        org.junit.Assert.assertEquals(Color.White, layouts.single().layoutInput.style.color)
    }

    @Test
    fun unavailableBannerIsAtTopOfPoster() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val api = Api(context, "http://127.0.0.1")
        val item =
            json(
                "id" to 2,
                "title" to "Matrix Reloaded",
                "kind" to "movie",
                "availability" to "missing",
            )
        rule.setContent { Shelf(api, "", listOf(item)) {} }
        val tile = rule.onNode(hasClickAction() and hasText("Matrix Reloaded"))
        val banner =
            rule.onNodeWithText(
                context.getString(R.string.unavailable).uppercase(),
                useUnmergedTree = true,
            )
        val bounds = tile.fetchSemanticsNode().boundsInRoot
        val ribbon = banner.assertIsDisplayed().fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue(ribbon.top < bounds.top + bounds.height * .05f)
        // Text semantics exclude the 8 dp inset on each side and the 3 dp focus gutter.
        val insets = with(rule.density) { 22.dp.toPx() }
        org.junit.Assert.assertEquals(bounds.width - insets, ribbon.width, 2f)
    }

    @Test
    fun posterMetadataMatchesWebForResumeSeasonAndMovie() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val locale = context.resources.configuration.locales[0]
        val episode =
            json(
                "kind" to "episode",
                "season_number" to 1,
                "episode_number" to 1,
                "duration_seconds" to 2639,
                "remaining_seconds" to 1199,
                "tmdb_score" to 7.6,
                "release_date" to "2017-12-06",
            )
        rule.setContent {
            Column {
                PosterDetails(episode, PosterContext.Resume)
                PosterDetails(episode, PosterContext.Season)
                PosterDetails(
                    json(
                        "kind" to "movie",
                        "year" to 1999,
                        "duration_seconds" to 8199,
                        "tmdb_score" to 8.3,
                    ),
                    PosterContext.Catalogue,
                )
            }
        }
        rule.onNodeWithText("S1 · E1").assertIsDisplayed()
        rule
            .onNodeWithText(context.getString(R.string.card_episode_number, "1"))
            .assertIsDisplayed()
        rule.onAllNodesWithText(context.getString(R.string.minutes, 43)).assertCountEquals(1)
        rule.onNodeWithText(context.resources.getQuantityString(R.plurals.minutes_left, 20, 20)).assertIsDisplayed()
        rule.onAllNodesWithText(releaseDate("2017-12-06", locale)).assertCountEquals(1)
        rule.onNodeWithText("1999").assertIsDisplayed()
        rule.onNodeWithText("2h16").assertIsDisplayed()
        rule.onAllNodesWithContentDescription("TMDB").assertCountEquals(1)
        rule
            .onNodeWithText(java.text.NumberFormat.getPercentInstance(locale).format(0.83))
            .assertIsDisplayed()
    }

    @Test
    fun openAndClosePreferencesFromAvatar() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        var signedOut = false
        rule.setContent {
            var show by remember { mutableStateOf(false) }
            AccountButton(AccountMenu("Alex", null, { show = true }, { signedOut = true }))
            if (show) Settings(remember { Options(context) }) { show = false }
        }
        val avatar = rule.onNodeWithContentDescription(context.getString(R.string.account_menu))
        avatar.requestFocus().performKeyInput { pressKey(Key.DirectionCenter) }
        val settings = rule.onNodeWithText(context.getString(R.string.settings))
        settings.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNodeWithText("HEVC").assertDoesNotExist()
        rule
            .onNodeWithText(context.getString(R.string.subtitles))
            .assertIsFocused()
            .performKeyInput {
                repeat(4) { pressKey(Key.DirectionDown) }
            }
        rule
            .onNodeWithText(context.getString(R.string.close_settings))
            .assertIsFocused()
            .performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNode(isDialog()).assertDoesNotExist()
        avatar.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        settings.performKeyInput { pressKey(Key.DirectionDown) }
        rule.onNodeWithText(context.getString(R.string.logout)).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.runOnIdle { org.junit.Assert.assertTrue(signedOut) }
    }

    @Test
    fun focusedTabDoesNotChangeSelectionUntilActivated() {
        rule.setContent {
            var active by remember { mutableStateOf("home") }
            CatalogueHeader(emptyList(), AccountMenu("Alex", null, {}, {}), active, "home") {
                active = it
            }
        }
        rule.waitUntil(5000) { rule.onNodeWithText("Watchlist").isDisplayed() }
        rule.onNode(isSelected()).assertIsFocused().performKeyInput { pressKey(Key.DirectionRight) }
        rule.onNodeWithText("Watchlist").assertIsFocused().assertIsNotSelected().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.onNodeWithText("Watchlist").assertIsSelected()
    }

    @Test
    fun selectSecondaryTrackUsingOnlyRemote() {
        val file =
            json(
                "audio_tracks" to
                    JsonArray(
                        listOf(
                            json("codec" to "aac", "stream_index" to 3, "language" to "fr"),
                            json("codec" to "ac3", "stream_index" to 9, "language" to "en"),
                        )
                    )
            )
        rule.setContent {
            var audio by remember { mutableIntStateOf(3) }
            Column {
                Row {
                    Action("A", Modifier.initialFocus()) {}
                    Action("B") {}
                }
                TrackButtons(file, audio, -1, { audio = it }, {})
            }
        }
        rule.waitUntil(5000) { rule.onNodeWithText("A").isDisplayed() }
        rule.onNodeWithText("A").assertIsFocused().performKeyInput { pressKey(Key.DirectionRight) }
        rule.onNodeWithText("B").assertIsFocused().performKeyInput { pressKey(Key.DirectionDown) }
        rule.onNodeWithText("AAC", substring = true).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.waitForIdle()
        rule
            .onAllNodesWithText("AAC", substring = true)
            .filterToOne(hasAnyAncestor(isPopup()))
            .assertIsFocused()
            .performKeyInput {
                pressKey(Key.DirectionDown)
            }
        rule.onNodeWithText("AC3", substring = true).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.waitForIdle()
        rule.onNodeWithText("AC3", substring = true).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.waitForIdle()
        rule
            .onAllNodesWithText("AC3", substring = true)
            .filterToOne(hasAnyAncestor(isPopup()))
            .assertIsFocused()
    }

    @Test
    fun infoScrollsAndReturnsFocusToOpener() {
        rule.setContent {
            var visible by remember { mutableStateOf(false) }
            Box(Modifier.fillMaxSize()) {
                Action("Info", Modifier.initialFocus()) { visible = true }
                if (visible)
                    InfoWindow({ visible = false }) {
                        repeat(24) { androidx.compose.material3.Text("Row $it") }
                    }
            }
        }
        rule.waitUntil(5000) { rule.onNodeWithText("Info").isDisplayed() }
        rule.onNodeWithText("Info").performKeyInput { pressKey(Key.DirectionCenter) }
        rule.waitUntil(5000) { rule.onNodeWithText("Row 0").isDisplayed() }
        rule.onNodeWithText("Row 23").assertIsNotDisplayed()
        rule.onNode(isFocused() and hasAnyAncestor(isPopup())).performKeyInput {
            repeat(10) { pressKey(Key.DirectionDown) }
        }
        rule.onNodeWithText("Row 23").assertIsDisplayed()
        rule.onNode(isFocused() and hasAnyAncestor(isPopup())).performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.onNodeWithText("Row 23").assertDoesNotExist()
        rule.onNodeWithText("Info").assertIsFocused()
    }
}
