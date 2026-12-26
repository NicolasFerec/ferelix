package app.ferelix

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material3.LocalContentColor
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalTestApi::class)
class CataloguePreviewTest {
    @get:Rule val rule = createComposeRule()

    @Test
    fun focusSelectsEpisodeAndActionsUseItsFileAndResumePosition() {
        val api = Api(InstrumentationRegistry.getInstrumentation().targetContext, "http://127.0.0.1")
        val film = json("id" to 3, "kind" to "movie", "title" to "Orbite", "year" to 2026)
        val episode = json(
            "id" to 4, "kind" to "episode", "title" to "Premier jour",
            "series_preview" to json("title" to "Les confins"),
            "season_number" to 2, "episode_number" to 3, "duration_seconds" to 3000,
            "resume_active" to true, "position_seconds" to 72, "playable_file_id" to 12, "availability" to "available",
            "overview" to "La nuit tombe sur le camp de base.",
            "trailer" to json("media_file_id" to 90),
        )
        val focus = PreviewFocus()
        val cards = listOf(film, episode)
        val starts = mutableListOf<Triple<Int, Int, Long>>()
        rule.setContent {
            CompositionLocalProvider(LocalContentColor provides Color.White) {
                Column(Modifier.fillMaxSize().background(Night)) {
                    val current = cards.firstOrNull { it.destination() == focus.selected } ?: film
                    PreviewPanel(api, current, current, focus, current.previewPlayback(null), false,
                        { item, file, at -> starts.add(Triple(item, file, at)) }, {}, 160.dp)
                    Shelf(api, "Continuer", cards, focusFirst = true, preview = focus, home = true) {}
                }
            }
        }
        rule.onNode(hasClickAction() and hasText("Orbite")).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionRight)
        }
        rule.onNodeWithText("La nuit tombe sur le camp de base.").assertIsDisplayed()
        val poster = rule.onNode(hasClickAction() and hasText("Les confins")).assertIsFocused()
        poster.performKeyInput { pressKey(Key.DirectionUp) }
        rule.onNode(isFocused()).performKeyInput {
            pressKey(Key.DirectionCenter)
            pressKey(Key.DirectionRight)
            pressKey(Key.DirectionCenter)
            pressKey(Key.DirectionDown)
        }
        poster.assertIsFocused()
        assertEquals(listOf(Triple(4, 12, 72000L), Triple(0, 90, 0L)), starts)
    }

    @Test
    fun verticalNavigationMovesThePreviewAndKeepsThePosterFocused() {
        val api = Api(InstrumentationRegistry.getInstrumentation().targetContext, "http://127.0.0.1")
        val shelves = (1..3).map { id ->
            val card = json("id" to id, "kind" to "movie", "title" to "Film $id", "overview" to "Synopsis $id")
            ShelfData("s$id", "Section $id", listOf(card))
        }
        rule.setContent {
            CatalogueShelves(api, shelves, androidx.compose.foundation.lazy.rememberLazyListState(),
                homePadding, { _, _, _ -> }, {}) { row, preview ->
                Shelf(api, row.name, row.cards, home = true, browse = json("id" to 10), preview = preview) {}
            }
        }
        fun poster(id: Int) = rule.onNode(hasClickAction() and hasText("Film $id"))
        poster(1).requestFocus()
        for ((step, id) in listOf(2, 3, 2, 1).withIndex()) {
            rule.onNode(isFocused()).performKeyInput {
                if (step < 2) pressKey(Key.DirectionDown) else {
                    // The active heading and preview actions remain accessible on the way up.
                    repeat(3) { pressKey(Key.DirectionUp) }
                }
            }
            poster(id).assertIsFocused().assertIsDisplayed()
            rule.onNodeWithText("Synopsis $id").assertIsDisplayed()
        }
    }
}
