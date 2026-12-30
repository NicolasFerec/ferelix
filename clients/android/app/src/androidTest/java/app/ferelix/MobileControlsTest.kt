package app.ferelix

import android.content.res.Configuration
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.verticalScroll
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalViewConfiguration
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.WindowInfo
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class MobileControlsTest {
    @get:Rule val rule = createComposeRule()
    private val context = InstrumentationRegistry.getInstrumentation().targetContext

    @Test
    fun horizontalShelfDragLocksPageUntilFingerLifts() {
        val api = Api(context, "http://127.0.0.1")
        val cards = (1..10).map { json("id" to it, "title" to "Movie $it", "kind" to "movie") }
        val config =
            Configuration(context.resources.configuration).apply {
                uiMode = Configuration.UI_MODE_TYPE_NORMAL
            }
        var clicks = 0
        rule.setContent {
            CompositionLocalProvider(LocalConfiguration provides config) {
                LazyColumn(Modifier.size(340.dp, 400.dp).testTag("page")) {
                    item { Shelf(api, "", cards) { clicks++ } }
                    item { Spacer(Modifier.height(800.dp)) }
                }
            }
        }
        val card = rule.onNodeWithText("Movie 1")
        val before = card.fetchSemanticsNode().boundsInRoot
        val page = rule.onNodeWithTag("page")
        page.performTouchInput {
            down(Offset(width * .45f, height * .58f))
            moveBy(Offset(-width * .11f, 0f), 50)
            moveBy(Offset(-width * .06f, -height * .14f), 50)
            moveBy(Offset(0f, -height * .16f), 50)
            advanceEventTime(200)
            up()
        }
        val after = card.fetchSemanticsNode().boundsInRoot
        assertTrue("Shelf must move left", after.left < before.left)
        assertEquals("Page stays put during horizontal drag", before.bottom, after.bottom, 1f)
        rule.runOnIdle { assertEquals(0, clicks) }
        card.performTouchInput { click() }
        rule.runOnIdle { assertEquals(1, clicks) }
        page.performTouchInput {
            down(Offset(width * .45f, height * .58f))
            moveBy(Offset(-width * .03f, -height * .15f), 50)
            advanceEventTime(200)
            up()
        }
        assertTrue(card.fetchSemanticsNode().boundsInRoot.bottom < after.bottom - after.height * .1f)
    }

    @Test
    fun slightHorizontalStartStillLetsPageScroll() {
        val page = ScrollState(0)
        val config =
            Configuration(context.resources.configuration).apply {
                uiMode = Configuration.UI_MODE_TYPE_NORMAL
            }
        var slop = 0f
        rule.setContent {
            CompositionLocalProvider(LocalConfiguration provides config) {
                slop = LocalViewConfiguration.current.touchSlop
                Column(Modifier.size(340.dp, 400.dp).verticalScroll(page)) {
                    Row(Modifier.touchScroll().testTag("row")) {
                        Box(Modifier.size(170.dp, 280.dp).testTag("first"))
                        Spacer(Modifier.size(600.dp, 280.dp))
                    }
                    Spacer(Modifier.height(800.dp))
                }
            }
        }
        val first = rule.onNodeWithTag("first")
        val right = first.fetchSemanticsNode().boundsInRoot.right
        rule.onNodeWithTag("row").performTouchInput {
            down(Offset(width * .3f, height * .8f))
            moveBy(Offset(-slop - 5.dp.toPx(), 0f), 50)
            moveBy(Offset(0f, -height * .35f), 50)
            advanceEventTime(200)
            up()
        }
        assertTrue(first.fetchSemanticsNode().boundsInRoot.right < right)
        rule.runOnIdle { assertTrue(page.value > 0) }
    }

    @Test
    fun verticalDragAtRowStartCanContinueDiagonally() {
        val page = ScrollState(0)
        val config =
            Configuration(context.resources.configuration).apply {
                uiMode = Configuration.UI_MODE_TYPE_NORMAL
            }
        rule.setContent {
            CompositionLocalProvider(LocalConfiguration provides config) {
                Column(Modifier.size(340.dp, 400.dp).testTag("page").verticalScroll(page)) {
                    Row(Modifier.touchScroll()) {
                        Box(Modifier.size(170.dp, 320.dp).testTag("first"))
                        Spacer(Modifier.size(600.dp, 320.dp))
                    }
                    Spacer(Modifier.height(800.dp))
                }
            }
        }
        val viewport = rule.onNodeWithTag("page")
        val first = rule.onNodeWithTag("first")
        val right = first.fetchSemanticsNode().boundsInRoot.right
        viewport.performTouchInput {
            down(Offset(width * .5f, height * .62f))
            moveBy(Offset(0f, -height * .1f), 50)
            moveBy(Offset(width * .12f, -height * .12f), 50)
        }
        val atEdge = rule.runOnIdle { page.value }
        assertTrue(atEdge > 0)
        assertEquals(right, first.fetchSemanticsNode().boundsInRoot.right, 1f)
        viewport.performTouchInput {
            moveBy(Offset(-width * .18f, -height * .12f), 50)
            advanceEventTime(200)
            up()
        }
        assertTrue(first.fetchSemanticsNode().boundsInRoot.right < right)
        rule.runOnIdle { assertTrue(page.value > atEdge) }
    }

    @Test
    fun privacyPolicyIsAvailableBeforeLogin() {
        rule.setContent { Connect {} }
        val policy = rule.onNodeWithText(context.getString(R.string.privacy_text))
        policy.assertDoesNotExist()
        rule.onNodeWithText(context.getString(R.string.privacy)).performClick()
        policy.assertExists()
        rule.onNodeWithText(context.getString(R.string.back)).performClick()
        policy.assertDoesNotExist()
    }

    @Test
    fun showEmptyMessageOnlyAfterDiscoveryFinishesWithoutResults() {
        var searching by mutableStateOf(true)
        var hosts by mutableStateOf(emptyMap<String, String>())
        rule.setContent {
            MobileConnect(
                address = "",
                edit = {},
                hosts = hosts,
                searching = searching,
                server = "",
                code = "",
                error = false,
                temporary = false,
                retry = {},
                connect = {},
                back = {},
            )
        }
        val empty = rule.onNodeWithText(context.getString(R.string.no_nearby_servers))
        empty.assertDoesNotExist()
        rule.runOnIdle { searching = false }
        empty.assertExists()
        rule.onNodeWithText(context.getString(R.string.manual)).assertDoesNotExist()
        rule.runOnIdle { hosts = mapOf("Cinema" to "http://192.168.1.10:8659") }
        empty.assertDoesNotExist()
        rule.onNodeWithText("Cinema").assertExists()
    }

    @Test
    fun passwordLoginScrollsInsideTheSafeAreaOnShortScreens() {
        val config =
            Configuration(context.resources.configuration).apply {
                uiMode = Configuration.UI_MODE_TYPE_NORMAL
            }
        rule.setContent {
            CompositionLocalProvider(LocalConfiguration provides config) {
                Box(Modifier.fillMaxWidth().height(240.dp)) {
                    Box(Modifier.fillMaxSize().safeDrawingPadding().testTag("safeArea"))
                    PasswordLogin("http://127.0.0.1", {}, {}, {}, browser = {})
                }
            }
        }
        val safe = rule.onNodeWithTag("safeArea").fetchSemanticsNode().boundsInRoot
        val last = rule.onNodeWithText(context.getString(R.string.forgot_password))
        last.performScrollTo().assertIsDisplayed()
        assertTrue(last.fetchSemanticsNode().boundsInRoot.bottom <= safe.bottom)
        val first = rule.onNodeWithText(context.getString(R.string.add_account))
        first.performScrollTo().assertIsDisplayed()
        assertTrue(first.fetchSemanticsNode().boundsInRoot.top >= safe.top)
    }

    @Test
    fun playbackHidesNavigationAndRestoresItOnExit() {
        var playing by mutableStateOf(false)
        lateinit var decor: android.view.View
        rule.setContent {
            decor = checkNotNull(LocalActivity.current).window.decorView
            if (playing) ImmersivePlayback()
        }
        fun navigationVisible() = rule.runOnUiThread {
            ViewCompat.getRootWindowInsets(decor)
                ?.isVisible(WindowInsetsCompat.Type.navigationBars())
        }
        val visible = navigationVisible()
        rule.runOnIdle { playing = true }
        rule.waitUntil(3000) { navigationVisible() == false }
        rule.runOnIdle { playing = false }
        rule.waitUntil(3000) { navigationVisible() == visible }
    }

    @Test
    fun touchPlaybackDistinguishesSingleTapAndBothSeekDirections() {
        var paused by mutableStateOf(false)
        var controls = false
        var taps = 0
        val jumps = mutableListOf<Long>()
        rule.setContent {
            TouchPlaybackSurface(
                Modifier.size(240.dp).testTag("video"),
                paused,
                toggle = {
                    taps++
                    paused = !paused
                },
                showControls = { controls = it },
                seek = { jumps.add(it) },
            )
        }
        val video = rule.onNodeWithTag("video")
        video.performTouchInput { click() }
        rule.mainClock.advanceTimeBy(600)
        rule.runOnIdle { assertTrue(paused && controls) }
        video.performTouchInput { click() }
        rule.mainClock.advanceTimeBy(600)
        rule.runOnIdle { assertTrue(!paused && !controls) }
        video.performTouchInput { doubleClick(Offset(width * .25f, centerY)) }
        video.performTouchInput { doubleClick(Offset(width * .75f, centerY)) }
        rule.runOnIdle {
            assertEquals(2, taps)
            assertEquals(listOf(-10000L, 10000L), jumps)
        }
    }

    @Test
    fun libraryDirectoryRetriesAndShowsEmptyState() {
        val api = Api(context, "http://127.0.0.1")
        var requests = 0
        rule.setContent {
            LibraryDirectory(
                api,
                HomeState(),
                refresh = { if (++requests == 1) throw java.io.IOException() },
                open = {},
            )
        }
        rule.onNodeWithText(context.getString(R.string.retry)).performClick()
        rule.onNodeWithText(context.getString(R.string.libraries_empty)).assertIsDisplayed()
    }

    @Composable
    private fun TouchWindow(widthDp: Int, content: @Composable () -> Unit) {
        val config = Configuration(LocalConfiguration.current).apply {
            uiMode = Configuration.UI_MODE_TYPE_NORMAL
            screenWidthDp = widthDp
        }
        val widthPx = with(LocalDensity.current) { widthDp.dp.roundToPx() }
        val window = LocalWindowInfo.current
        val resized = object : WindowInfo by window {
            override val containerSize = IntSize(widthPx, window.containerSize.height)
        }
        CompositionLocalProvider(
            LocalConfiguration provides config,
            LocalWindowInfo provides resized,
            content = content,
        )
    }

    @Test
    fun tvRailOpensLibraryDirectlyWithoutBottomTabs() {
        var route = ""
        val library = json("name" to "Cinema", "id" to 7, "library_type" to "movie")
        rule.setContent {
            val config = Configuration(LocalConfiguration.current).apply {
                uiMode = Configuration.UI_MODE_TYPE_TELEVISION
            }
            CompositionLocalProvider(LocalConfiguration provides config) {
                val go: (String) -> Unit = { route = it }
                CatalogueFrame("home", listOf(library), AccountMenu("Demo", null, {}, {}), go) {
                    CatalogueHeader(listOf(library), AccountMenu("Demo", null, {}, {}), "home", go = go)
                }
            }
        }
        rule.onNodeWithText(context.getString(R.string.library)).assertDoesNotExist()
        rule.onNodeWithContentDescription("Cinema").performClick()
        rule.runOnIdle { assertEquals("library/7/movie", route) }
        rule.onNodeWithContentDescription(context.getString(R.string.search)).assertIsDisplayed()
    }

    @Test
    fun phoneTabsOpenLibraryAndSearch() = checkBottomTabs(360)

    @Test
    fun wideTouchTabsOpenLibraryAndSearch() = checkBottomTabs(800)

    private fun checkBottomTabs(widthDp: Int) {
        var route by mutableStateOf("home")
        val library = json("name" to "Cinema", "id" to 7, "library_type" to "movie")
        val api = Api(context, "http://127.0.0.1")
        val state = HomeState(libraries = listOf(library))
        rule.setContent {
            TouchWindow(widthDp) {
                Box(Modifier.size(360.dp, 340.dp)) {
                    CatalogueLayout(route, { route = it }) {
                        if (route == "library") {
                            LibraryDirectory(api, state, refresh = {}) { route = it }
                        }
                    }
                }
            }
        }
        rule.onNodeWithText("Cinema").assertDoesNotExist()
        rule.onNodeWithText(context.getString(R.string.library)).performTouchInput { click() }
        rule.runOnIdle { assertEquals("library", route) }
        rule.onNodeWithText(context.getString(R.string.libraries)).assertIsDisplayed()
        rule.onNodeWithText("Cinema").performClick()
        rule.runOnIdle { assertEquals("library/7/movie", route) }
        rule.onNodeWithText(context.getString(R.string.search)).performTouchInput { click() }
        rule.runOnIdle { assertEquals("search", route) }
    }
}
