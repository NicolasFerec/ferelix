package app.ferelix

import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toPixelMap
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import androidx.media3.common.VideoSize
import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalTestApi::class)
class PlayerControlsTest {
    @get:Rule val rule = createComposeRule()
    private val context = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun gammaRespondsToRemoteTouchAndReset() {
        var steps by mutableIntStateOf(0)
        rule.setContent {
            Column(Modifier.width(276.dp)) {
                GammaControls(GammaProfile.SDR, steps) { steps = it }
            }
        }
        val slider = rule.onNodeWithContentDescription(context.getString(R.string.gamma))
        slider.assertIsFocused().performKeyInput { pressKey(Key.DirectionLeft) }
        rule.runOnIdle { assertEquals(-1, steps) }
        slider.performKeyInput { pressKey(Key.DirectionRight) }
        rule.runOnIdle { assertEquals(0, steps) }
        slider.performTouchInput { swipe(center, percentOffset(0.99f, 0.5f), 400) }
        rule.runOnIdle { assertEquals(30, steps) }
        rule.onNodeWithText(context.getString(R.string.gamma_reset)).performClick()
        rule.runOnIdle { assertEquals(0, steps) }
    }

    @Test
    fun confirmPrioritizesSkipAndUndoWithoutTogglingPlayback() {
        var jumps by mutableIntStateOf(0)
        var toggles = 0
        rule.setContent {
            val skip: (() -> Unit)? = if (jumps < 2) ({ jumps++ }) else null
            Box(
                Modifier.fillMaxSize()
                    .playerConfirm(
                        active = true,
                        controlsVisible = false,
                        timeline = false,
                        showControls = {},
                        toggle = { toggles++ },
                        skip = skip,
                    )
                    .testTag("video")
                    .initialFocus()
                    .focusable()
            )
        }
        val screen = rule.onNodeWithTag("video").assertIsFocused()
        screen.performKeyInput {
            keyDown(Key.DirectionCenter)
            advanceEventTime(800)
            keyUp(Key.DirectionCenter)
        }
        rule.runOnIdle { assertEquals(1, jumps) }
        screen.performKeyInput { pressKey(Key.Enter) }
        rule.runOnIdle {
            assertEquals(2, jumps)
            assertEquals(0, toggles)
        }
        screen.performKeyInput { pressKey(Key.DirectionCenter) }
        rule.runOnIdle { assertEquals(1, toggles) }
    }

    @Test
    fun centerPausesOnDownAndDoesNotActivateTheNewlyFocusedPlayButtonOnRelease() {
        var visible by mutableStateOf(false)
        var toggles = 0
        rule.setContent {
            Box(
                Modifier.fillMaxSize()
                    .playerConfirm(
                        active = true,
                        controlsVisible = visible,
                        timeline = false,
                        showControls = { visible = true },
                        toggle = { toggles++ },
                    )
                    .testTag("video")
                    .initialFocus()
                    .focusable()
            ) {
                if (visible) Action("Play", Modifier.initialFocus()) { toggles++ }
            }
        }
        val screen = rule.onNodeWithTag("video")
        screen.assertIsFocused().performKeyInput { keyDown(Key.DirectionCenter) }
        val play = rule.onNodeWithText("Play")
        play.assertIsFocused()
        assertEquals(1, toggles)
        screen.performKeyInput {
            advanceEventTime(800)
            keyUp(Key.DirectionCenter)
        }
        rule.runOnIdle { assertEquals(1, toggles) }
        play.performKeyInput { pressKey(Key.DirectionCenter) }
        rule.runOnIdle { assertEquals(2, toggles) }
    }

    @Test
    fun endScreenSeparatesMetadataFromActionsAndRespectsAutoplay() {
        var seconds by mutableStateOf<Int?>(7)
        var plays = 0
        var exits = 0
        rule.setContent {
            NextEpisodeScreen(
                episode = json("title" to "Le retour", "season_number" to 2, "episode_number" to 1),
                series = "Orbite",
                artwork = null,
                seconds = seconds,
                onPlay = { plays++ },
                onBack = { exits++ },
            )
        }
        rule.onNodeWithText("Le retour").assertIsDisplayed()
        rule.onNodeWithText("Orbite · ", substring = true).assertIsDisplayed()
        val timer = rule.onNodeWithText(context.getString(R.string.next_countdown, 7))
        timer.assertIsDisplayed()
        rule.runOnIdle { seconds = null }
        timer.assertDoesNotExist()
        val play = rule.onNodeWithText(context.getString(R.string.play_now))
        if (isTelevision(context.resources.configuration.uiMode))
            play.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        else play.performTouchInput { click() }
        rule.onNodeWithText(context.getString(R.string.back)).performClick()
        assertEquals(1, plays)
        assertEquals(1, exits)
    }

    @Test
    fun repeatedSeeksRefreshTheIndicatorAndReplaceThePreviousDirection() {
        var feedback by mutableStateOf<TransportFeedback?>(TransportFeedback(Glyph.Pause))
        rule.setContent { TransportIndicator(feedback) { feedback = null } }
        rule.onNodeWithTag("feedback-Pause").assertIsDisplayed()
        rule.runOnIdle { feedback = TransportFeedback(Glyph.Forward) }
        rule.onNodeWithTag("feedback-Pause").assertDoesNotExist()
        rule.onNodeWithTag("feedback-Forward").assertIsDisplayed()
        rule.runOnIdle { feedback = TransportFeedback(Glyph.Rewind) }
        rule.mainClock.advanceTimeBy(500)
        rule.runOnIdle { feedback = TransportFeedback(Glyph.Rewind) }
        rule.mainClock.advanceTimeBy(450)
        rule.onNodeWithTag("feedback-Rewind").assertIsDisplayed()
        rule.mainClock.advanceTimeBy(500)
        rule.onNodeWithTag("feedback-Rewind").assertDoesNotExist()
    }

    @Test
    fun nextEpisodeAcceptsTouchOrRemoteActivation() {
        var clicks = 0
        rule.setContent { NextEpisodeButton { clicks++ } }
        val next = rule.onNodeWithContentDescription(context.getString(R.string.play_next))
        if (isTelevision(context.resources.configuration.uiMode))
            next.requestFocus().performKeyInput { pressKey(Key.DirectionCenter) }
        else next.performTouchInput { click() }
        rule.runOnIdle { assertEquals(1, clicks) }
    }

    @Test
    fun timelineKeepsBlueAndShowsTheWholeThumbAtBothEnds() {
        var focused by mutableStateOf(false)
        var progress by mutableFloatStateOf(.5f)
        rule.setContent {
            Box(Modifier.width(240.dp).testTag("timeline")) {
                PlaybackTimeline(progress, 1f, focused)
            }
        }
        val bar = rule.onNodeWithTag("timeline")
        fun pixels() = bar.captureToImage().toPixelMap()
        val normal = pixels()
        val x = normal.width / 4
        val y = normal.height / 2
        assertEquals(Blue, normal[x, y])
        rule.runOnIdle { focused = true }
        val active = pixels()
        assertEquals(Blue, active[x, y])
        assertEquals(normal.height, active.height)
        for (position in listOf(0f, .5f, 1f)) {
            rule.runOnIdle { progress = position }
            val image = pixels()
            val diameter = (0 until image.width).count { image[it, y] == Color.White }
            assertEquals(image.height.toFloat(), diameter.toFloat(), 2f)
        }
    }

    @Test
    fun headingFollowsEpisodeAndFallsBackToFile() {
        var item by
            mutableStateOf<Obj?>(
                json(
                    "kind" to "episode",
                    "series_preview" to json("title" to "Happy!"),
                    "season_number" to 1,
                    "episode_number" to 2,
                    "title" to "Pilot",
                )
            )
        rule.setContent { PlayerHeading(item, json("file_name" to "Movie.mkv")) }
        rule.onNodeWithText("Happy!").assertIsDisplayed()
        val number = context.getString(R.string.card_episode_number, "2")
        rule
            .onNodeWithText(context.getString(R.string.card_season) + " 1 · $number · Pilot")
            .assertIsDisplayed()
        rule.runOnIdle {
            item = json("kind" to "episode", "episode_number" to 2, "title" to "Pilot")
        }
        rule.onNodeWithText(number).assertIsDisplayed()
        rule.runOnIdle { item = json("kind" to "movie", "title" to "Matrix") }
        rule.onNodeWithText("Matrix").assertIsDisplayed()
        rule.onNodeWithText(number).assertDoesNotExist()
        rule.runOnIdle { item = null }
        rule.onNodeWithText("Movie.mkv").assertIsDisplayed()
    }

    @Test
    fun tracksAndQualityFollowRemoteSelection() {
        val file =
            json(
                "audio_tracks" to
                    JsonArray(
                        listOf(
                            json(
                                "language" to "fr",
                                "codec" to "ac3",
                                "channels" to 6,
                                "stream_index" to 1,
                                "bitrate" to 640000,
                            ),
                            json(
                                "language" to "en",
                                "codec" to "dts",
                                "stream_index" to 2,
                                "technologies" to JsonArray(listOf(JsonPrimitive("DTS:X"))),
                            ),
                        )
                    ),
                "subtitle_tracks" to
                    JsonArray(
                        listOf(json("language" to "fr", "codec" to "subrip", "stream_index" to 3))
                    ),
            )
        val choices =
            listOf(
                json("width" to 3840, "height" to 1600, "is_original" to true),
                json("height" to 720),
            )
        var size by mutableStateOf(VideoSize(3840, 1600))
        rule.setContent {
            var audio by remember { mutableIntStateOf(1) }
            var sub by remember { mutableIntStateOf(-1) }
            var height by remember { mutableIntStateOf(0) }
            Row(Modifier.fillMaxWidth()) {
                Action("Play", Modifier.initialFocus()) {}
                TrackButtons(
                    file,
                    audio,
                    sub,
                    { audio = it },
                    { sub = it },
                    compact = true,
                    modifier = Modifier.weight(1f),
                )
                QualityMenu(choices, height, size, {}, listOf("Dolby Vision")) { height = it }
                Action("Info") {}
            }
        }
        fun key(label: String, key: Key) {
            rule.onNodeWithText(label, substring = true).assertIsFocused().performKeyInput {
                pressKey(key)
            }
        }
        val original = context.getString(R.string.original_quality) + " (3840x1600)"
        rule.onNodeWithText(original).assertIsDisplayed()
        rule.onNodeWithContentDescription("Dolby Vision").assertIsDisplayed()
        rule.runOnIdle { size = VideoSize(1280, 720) }
        rule.onNodeWithText(context.getString(R.string.auto) + " (1280x720)").assertIsDisplayed()
        rule.onNodeWithContentDescription("Dolby Vision").assertDoesNotExist()
        rule.runOnIdle { size = VideoSize(3840, 1600) }
        key("Play", Key.DirectionRight)
        key("AC3 5.1", Key.DirectionCenter)
        key("640 Kbps", Key.DirectionDown)
        key("DTS", Key.DirectionCenter)
        rule.onNodeWithContentDescription("DTS:X").assertIsDisplayed()
        key("DTS", Key.DirectionRight)
        key(context.getString(R.string.off), Key.DirectionCenter)
        rule.onNode(isFocused() and hasAnyAncestor(isPopup())).performKeyInput {
            pressKey(Key.DirectionDown)
        }
        key("SRT", Key.DirectionCenter)
        key("SRT", Key.DirectionRight)
        key(original, Key.DirectionCenter)
        rule.onNode(isFocused() and hasAnyAncestor(isPopup())).performKeyInput {
            pressKey(Key.DirectionDown)
        }
        key("720p", Key.DirectionCenter)
        key("720p", Key.DirectionRight)
        rule.onNodeWithText("Info").assertIsFocused()
    }
}
