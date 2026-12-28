package app.ferelix

import android.content.res.Configuration
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.material3.LocalContentColor
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.*
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalResources
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.*
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test

class SkeletonLayoutTest {
    @get:Rule val rule = createComposeRule()
    private val api by lazy {
        Api(InstrumentationRegistry.getInstrumentation().targetContext, "http://127.0.0.1")
    }
    private val movies =
        List(12) {
            json(
                "id" to it + 1,
                "kind" to "movie",
                "title" to "Movie",
                "year" to 2020,
                "duration_seconds" to 5900,
                "tmdb_score" to 7.8,
            )
        }

    @Test
    fun narrowCardsKeepTheScoreBesideTheYear() {
        rule.setContent {
            Box(Modifier.width(126.dp)) { PosterDetails(movies.first(), PosterContext.Catalogue) }
        }
        val year = rule.onNodeWithText("2020").fetchSemanticsNode().boundsInRoot
        val logo = rule.onNodeWithContentDescription("TMDB").fetchSemanticsNode().boundsInRoot
        assertTrue(logo.left > year.right)
        assertEquals(year.center.y, logo.center.y, 2f)
    }

    @Test
    fun gridCaptionKeepsTitleAndDetailsOnAdjacentLines() {
        rule.setContent {
            Box(Modifier.width(126.dp).testTag("caption")) {
                PosterDetails(movies.first(), PosterContext.Catalogue, gridTitle = "Movie")
            }
        }
        val expected = with(rule.density) { 12.dp + 20.sp.toDp() + 16.sp.toDp() }
        rule.onNodeWithTag("caption").assertHeightIsEqualTo(expected)
    }

    @Test
    fun cardHeightsMatch() {
        val episode =
            json(
                "id" to 50,
                "kind" to "episode",
                "title" to "Episode",
                "episode_number" to 1,
                "release_date" to "2020-03-01",
                "duration_seconds" to 2500,
            )
        var i by mutableIntStateOf(0)
        rule.setContent {
            Row {
                val width = listOf(132.dp, 175.dp, 207.dp, 140.dp, 126.dp)[i]
                val context =
                    when (i) {
                        2 -> PosterContext.Season
                        3 -> PosterContext.Collection
                        else -> PosterContext.Catalogue
                    }
                key(i) {
                    Box(Modifier.width(width).testTag("blank$i")) {
                        PosterSkeleton(context = context)
                    }
                    Box(Modifier.width(width).testTag("loaded$i")) {
                        if (i == 2) Poster(api, episode, context = PosterContext.Season) {}
                        else if (i == 4) Poster(api, movies.first(), gridEntry = GridEntry(movies.first())) {}
                        else Poster(api, movies.first(), context = context) {}
                    }
                }
            }
        }
        for (index in 0..4) {
            rule.runOnIdle { i = index }
            fun height(tag: String) = rule.onNodeWithTag("$tag$i").fetchSemanticsNode().size.height
            assertEquals("height for card $i", height("loaded"), height("blank"))
        }
        rule.onNodeWithContentDescription("Movie, 2020", substring = true, useUnmergedTree = true)
            .assertExists()
    }

    // Sample the centre column of the poster, clear of title text and rounded corners.
    private fun posterEdges(x: Dp): List<Int> {
        val image = rule.onRoot().captureToImage()
        val pixels = image.toPixelMap()
        val column = with(rule.density) { x.roundToPx() }
        var start = -1
        val edges = mutableListOf<Int>()
        for (y in 0..pixels.height) {
            val inside = y < pixels.height && pixels[column, y].toArgb() == Panel.toArgb()
            if (inside && start == -1) start = y
            if (!inside && start != -1) {
                if (y - start > with(rule.density) { 40.dp.roundToPx() })
                    edges.addAll(listOf(start, y))
                start = -1
            }
        }
        assertTrue("No poster at $x", edges.isNotEmpty())
        return edges
    }

    @Test
    fun frenchAiringRibbonFitsWithAndWithoutWatchedBadge() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val french = Configuration(context.resources.configuration).apply {
            setLocale(java.util.Locale.FRANCE)
        }
        val resources = context.createConfigurationContext(french).resources
        var width by mutableStateOf(PhonePosters(392.dp).cardWidth)
        rule.setContent {
            CompositionLocalProvider(
                LocalResources provides resources,
                LocalContentColor provides Color.White,
            ) {
                Row(Modifier.background(Night).padding(32.dp)) {
                    for (watched in listOf(false, true)) {
                        val series = json(
                            "id" to if (watched) 1 else 2,
                            "title" to "",
                            "kind" to "series",
                            "series_status" to "airing",
                            "watched" to watched,
                        )
                        Poster(api, series, Modifier.width(width)) {}
                    }
                }
            }
        }
        for (size in listOf(PhonePosters(392.dp).cardWidth, PhonePosters(350.dp).cardWidth)) {
            rule.runOnIdle { width = size }
            val labels = rule.onAllNodesWithText("EN DIFFUSION", useUnmergedTree = true)
            labels.assertCountEquals(2)
            val badge = rule.onNodeWithText("✓", useUnmergedTree = true).fetchSemanticsNode()
            repeat(2) { index ->
                val node = labels[index].fetchSemanticsNode()
                val layouts = mutableListOf<TextLayoutResult>()
                node.config[SemanticsActions.GetTextLayoutResult].action!!.invoke(layouts)
                val layout = layouts.single()
                assertEquals(1, layout.lineCount)
                assertFalse(layout.hasVisualOverflow)
                if (index == 1) assertTrue(node.boundsInRoot.right <= badge.boundsInRoot.left)
            }
        }
    }

    @Test
    fun onlyPhonesUseCompactShelvesAlignedWithTheWordmark() {
        var mode by mutableIntStateOf(Configuration.UI_MODE_TYPE_NORMAL)
        var smallestWidth by mutableIntStateOf(411)
        var libraryWidth = 0f
        rule.setContent {
            val configuration =
                Configuration(LocalConfiguration.current).apply {
                    uiMode = mode
                    smallestScreenWidthDp = smallestWidth
                }
            CompositionLocalProvider(LocalConfiguration provides configuration) {
                Column {
                    CatalogueHeader(emptyList(), AccountMenu("Demo", null, {}, {}), "home") {}
                    libraryWidth = with(rule.density) { libraryCardWidth().toPx() }
                    Shelf(api, "Heading", movies) {}
                }
            }
        }
        fun firstCard() = rule.onAllNodesWithText("Movie")[0].fetchSemanticsNode().boundsInRoot
        val logo = rule.onNodeWithContentDescription("Ferelix").fetchSemanticsNode().boundsInRoot
        val heading = rule.onNodeWithText("Heading").fetchSemanticsNode().boundsInRoot
        val scale = rule.density.density
        assertEquals(logo.left + 5 * scale, heading.left, 2f)
        assertEquals(heading.left, firstCard().left + 3 * scale, 2f)
        assertEquals(libraryWidth, firstCard().width, 2f)
        rule.runOnIdle { smallestWidth = 600 }
        assertEquals(firstCard().width, libraryWidth, 2f)
        rule.runOnIdle {
            smallestWidth = 480
            mode = Configuration.UI_MODE_TYPE_TELEVISION
        }
        assertEquals(firstCard().width, libraryWidth, 2f)
    }

    @Test
    fun shelfPostersStayInPlace() {
        var loading by mutableStateOf(true)
        rule.setContent {
            Box(Modifier.fillMaxSize().background(Night)) {
                if (loading) CatalogueSkeleton()
                else
                    CatalogueShelves(api, listOf(ShelfData("a", "Heading", movies)),
                        androidx.compose.foundation.lazy.rememberLazyListState(), homePadding) { row, preview ->
                        Shelf(api, row.name, row.cards, preview = preview) {}
                    }
            }
        }
        // Sample away from the fallback title painted on cards without artwork.
        val before = posterEdges(135.dp)
        rule.runOnIdle { loading = false }
        assertEquals(before, posterEdges(135.dp))
    }

    @Test
    fun searchResultsStayInPlace() {
        var loading by mutableStateOf(true)
        rule.setContent {
            LazyVerticalGrid(
                GridCells.Fixed(TV_POSTER_COLUMNS),
                Modifier.fillMaxSize().background(Night),
                contentPadding = PaddingValues(32.dp, 10.dp),
                horizontalArrangement = readerColumns,
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (loading) loadingSection(TV_POSTER_COLUMNS) else section("Films", movies, api) {}
            }
        }
        val before = posterEdges(112.dp)
        rule.runOnIdle { loading = false }
        assertEquals(before, posterEdges(112.dp))
    }

    @Test
    fun detailPostersStayInPlace() {
        var loading by mutableStateOf(true)
        var kind by mutableStateOf("movie")
        rule.setContent {
            Box(Modifier.fillMaxSize().background(Night)) {
                if (loading) DetailSkeleton(kind) {}
                else
                    DetailIntro(
                        null, false, Modifier, {},
                        poster = { Box(it.testTag("poster")) },
                        heading = { Text("Title") },
                    ) {
                        DetailTagline("An adventure")
                    }
            }
        }
        for (type in listOf("movie", "episode")) {
            rule.runOnIdle {
                kind = type
                loading = true
            }
            val before = posterEdges(80.dp)
            rule.runOnIdle { loading = false }
            assertEquals(before, posterEdges(80.dp))
            val poster = rule.onNodeWithTag("poster").fetchSemanticsNode().boundsInRoot
            val title = rule.onNodeWithText("Title").fetchSemanticsNode().boundsInRoot
            val tagline = rule.onNodeWithText("An adventure").fetchSemanticsNode().boundsInRoot
            val root = rule.onRoot().fetchSemanticsNode().boundsInRoot
            if (root.width < root.height && with(rule.density) { root.width.toDp() < 600.dp }) {
                assertTrue(title.left >= poster.right)
                assertTrue(tagline.top >= poster.bottom)
                assertEquals(poster.left, tagline.left, 1f)
            }
        }
    }

    @Test
    fun portraitAndFilmographyStayInPlace() {
        var loading by mutableStateOf(true)
        rule.setContent {
            Box(Modifier.fillMaxSize().background(Night)) {
                if (loading) PersonSkeleton()
                else
                    LazyVerticalGrid(
                        GridCells.Fixed(TV_POSTER_COLUMNS),
                        contentPadding = personPadding,
                        horizontalArrangement = readerColumns,
                        verticalArrangement = personRows,
                    ) {
                        item(span = { GridItemSpan(maxLineSpan) }) {
                            PersonHeader({ Box(it) }) { Text("Name", fontSize = 26.sp) }
                        }
                        section("Credits", movies, api) {}
                    }
            }
        }
        val before = posterEdges(112.dp)
        rule.runOnIdle { loading = false }
        assertEquals(before, posterEdges(112.dp))
    }
}
