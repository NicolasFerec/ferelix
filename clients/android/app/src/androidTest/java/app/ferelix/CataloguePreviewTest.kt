package app.ferelix

import androidx.compose.ui.unit.dp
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
    fun moreCardOpensTheSameShelfAndPreviewDoesNotTakeFocus() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val api = Api(ctx, "http://127.0.0.1")
        val film = json("id" to 3, "kind" to "movie", "title" to "Orbite")
        val browse = json("kind" to "shelf", "library_id" to 2, "playlist_id" to 4)
        val shelves = listOf(ShelfData("row", "Films", listOf(film), browse))
        val opened = mutableListOf<Obj>()
        rule.setContent {
            CatalogueShelves(api, shelves, androidx.compose.foundation.lazy.rememberLazyListState(),
                homePadding) { row, preview ->
                Shelf(api, row.name, row.cards, browse = row.browse, preview = preview) { opened.add(it) }
            }
        }
        val poster = rule.onNode(hasClickAction() and hasText("Orbite"))
        poster.requestFocus().performKeyInput { pressKey(Key.DirectionUp) }
        poster.assertIsFocused().performKeyInput { pressKey(Key.DirectionRight) }
        rule.onNode(hasClickAction() and hasText(ctx.getString(R.string.more_text)))
            .assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNode(hasClickAction() and hasText("Films", substring = true)).performClick()
        assertEquals(listOf(browse, browse), opened)
    }

    @Test
    fun previewShowsOnlyOneLocalizedGenre() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val api = Api(ctx, "http://127.0.0.1")
        val film = json("id" to 1, "kind" to "movie", "title" to "Orbite",
            "genres" to kotlinx.serialization.json.JsonArray(listOf(
                json("id" to 10765, "name" to "Sci-Fi & Fantasy"),
                json("id" to 10759, "name" to "Action & Adventure")
            )))
        rule.setContent { PreviewPanel(api, film, film, 160.dp) }
        rule.onNodeWithText(ctx.getString(R.string.science_fiction)).assertIsDisplayed()
        rule.onNode(hasClickAction()).assertDoesNotExist()
    }

    @Test
    fun shortAndLongSummariesKeepTheSameCompactShelfPosition() {
        val api = Api(InstrumentationRegistry.getInstrumentation().targetContext, "http://127.0.0.1")
        val summary = (1..6).joinToString("\n") { "Line $it" }
        val cards = listOf("Short", summary).mapIndexed { i, text ->
            json("id" to i + 1, "title" to "Film $i", "file_name" to "film$i",
                "year" to 2026, "overview" to text)
        }
        val shelves = listOf(ShelfData("row", "Films", cards))
        rule.setContent {
            CatalogueShelves(api, shelves, androidx.compose.foundation.lazy.rememberLazyListState(),
                homePadding) { row, preview ->
                Shelf(api, row.name, row.cards, preview = preview) {}
            }
        }
        val first = rule.onNode(hasClickAction() and hasText("Film 0"))
        first.requestFocus()
        rule.onNodeWithText("Short").assertIsDisplayed()
        val top = rule.onNodeWithText("Films").getUnclippedBoundsInRoot().top
        check(top <= 220.dp)
        first.performKeyInput { pressKey(Key.DirectionRight) }
        rule.waitUntil(2000) { rule.onAllNodesWithText(summary).fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText(summary).assertIsDisplayed()
        assertEquals(top, rule.onNodeWithText("Films").getUnclippedBoundsInRoot().top)
    }

    @Test
    fun onlyTruncatedSummariesOfferTheFocusedCardsDetails() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val api = Api(ctx, "http://127.0.0.1")
        val cards = listOf("Short", "Very long summary. ".repeat(100)).mapIndexed { i, text ->
            json("id" to i + 1, "title" to "Film $i", "file_name" to "film$i", "overview" to text)
        }
        val opened = mutableListOf<Obj>()
        rule.setContent {
            CatalogueShelves(api, listOf(ShelfData("row", "Films", cards)),
                androidx.compose.foundation.lazy.rememberLazyListState(), homePadding) { row, preview ->
                Shelf(api, row.name, row.cards, preview = preview) { opened.add(it) }
            }
        }
        val more = hasClickAction() and hasText(ctx.getString(R.string.more_text))
        val first = rule.onNode(hasClickAction() and hasText("Film 0"))
        first.requestFocus()
        rule.onNodeWithText("Short").assertIsDisplayed()
        rule.onNode(more).assertDoesNotExist()
        first.performKeyInput { pressKey(Key.DirectionRight) }
        rule.waitUntil(3000) { rule.onAllNodes(more).fetchSemanticsNodes().isNotEmpty() }
        val second = rule.onNode(hasClickAction() and hasText("Film 1"))
        second.assertIsFocused().performKeyInput { pressKey(Key.DirectionUp) }
        rule.onNode(more).assertIsFocused().performKeyInput { pressKey(Key.DirectionDown) }
        second.assertIsFocused().performKeyInput { pressKey(Key.DirectionUp) }
        rule.onNode(more).assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        assertEquals(listOf(cards.last()), opened)
    }

    @Test
    fun rapidKeyPressesKeepTheLastPreviewUntilFocusSettles() {
        val api = Api(InstrumentationRegistry.getInstrumentation().targetContext, "http://127.0.0.1")
        val cards = (1..3).map {
            json("id" to it, "title" to "Film $it", "file_name" to "film$it", "overview" to "Synopsis $it")
        }
        val shelves = listOf(ShelfData("row", "Films", cards))
        rule.setContent {
            CatalogueShelves(api, shelves, androidx.compose.foundation.lazy.rememberLazyListState(),
                homePadding) { row, preview ->
                Shelf(api, row.name, row.cards, preview = preview) {}
            }
        }
        rule.onNode(hasClickAction() and hasText("Film 1")).requestFocus()
        rule.onNodeWithText("Synopsis 1").assertIsDisplayed()
        rule.mainClock.autoAdvance = false
        repeat(2) {
            rule.onNode(isFocused()).performKeyInput { pressKey(Key.DirectionRight) }
            rule.mainClock.advanceTimeBy(48)
            rule.onNodeWithText("Synopsis 1").assertIsDisplayed()
        }
        rule.mainClock.advanceTimeBy(200)
        rule.mainClock.autoAdvance = true
        rule.onNode(hasClickAction() and hasText("Film 3")).assertIsFocused()
        rule.waitUntil(2000) { rule.onAllNodesWithText("Synopsis 3").fetchSemanticsNodes().isNotEmpty() }
        rule.onNodeWithText("Synopsis 3").assertIsDisplayed()
    }

    @Test
    fun reversingMidTransitionReturnsToTheSameHeightAndPoster() {
        val api = Api(InstrumentationRegistry.getInstrumentation().targetContext, "http://127.0.0.1")
        val shelves = (1..4).map { id ->
            val card = json("id" to id, "title" to "Film $id", "file_name" to "film$id",
                "overview" to "Synopsis $id")
            ShelfData("s$id", "Section $id", listOf(card))
        }
        rule.setContent {
            CatalogueShelves(api, shelves, androidx.compose.foundation.lazy.rememberLazyListState(),
                homePadding) { row, preview ->
                Shelf(api, row.name, row.cards, preview = preview) {}
            }
        }
        fun poster(id: Int) = rule.onNode(hasClickAction() and hasText("Film $id"))
        fun top(id: Int) = poster(id).fetchSemanticsNode().positionInRoot.y
        poster(1).requestFocus()
        val initial = top(1)
        val below = top(2)
        rule.mainClock.autoAdvance = false
        poster(1).performKeyInput { pressKey(Key.DirectionDown) }
        rule.mainClock.advanceTimeBy(80)
        val outgoing = initial - top(1)
        val incoming = below - top(2)
        check(outgoing > incoming && incoming > 0 && top(2) > initial)
        poster(2).assertIsFocused().performKeyInput { pressKey(Key.DirectionUp) }
        rule.mainClock.advanceTimeBy(400)
        rule.mainClock.autoAdvance = true
        poster(1).assertIsFocused()
        assertEquals(initial, top(1), 1f)
        for (id in 2..4) {
            poster(id - 1).performKeyInput { pressKey(Key.DirectionDown) }
            poster(id).assertIsFocused()
            assertEquals(initial, top(id), 1f)
        }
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
                homePadding) { row, preview ->
                Shelf(api, row.name, row.cards, home = true, browse = json("id" to 10), preview = preview) {}
            }
        }
        fun poster(id: Int) = rule.onNode(hasClickAction() and hasText("Film $id"))
        poster(1).requestFocus()
        for ((step, id) in listOf(2, 3, 2, 1).withIndex()) {
            rule.onNode(isFocused()).performKeyInput {
                pressKey(if (step < 2) Key.DirectionDown else Key.DirectionUp)
            }
            poster(id).assertIsFocused().assertIsDisplayed()
            rule.waitUntil(3000) { rule.onAllNodesWithText("Synopsis $id").fetchSemanticsNodes().isNotEmpty() }
            rule.onNodeWithText("Synopsis $id").assertIsDisplayed()
        }
    }
}
