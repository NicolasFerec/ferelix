package app.ferelix

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.gestures.LocalBringIntoViewSpec
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.verticalScroll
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
    fun focusedShelfRequestsPostersBeforeTheyAreVisible() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        java.net.ServerSocket(0, 10, java.net.InetAddress.getByName("127.0.0.1")).use { server ->
            val api = Api(context, "http://127.0.0.1:${server.localPort}")
            val cards =
                List(12) {
                    json(
                        "kind" to "movie",
                        "id" to it,
                        "title" to "Movie $it",
                        "poster_url" to "/api/v1/$it",
                    )
                }
            val requests = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()
            val worker =
                kotlin.concurrent.thread(isDaemon = true) {
                    while (!server.isClosed) {
                        val socket =
                            try {
                                server.accept()
                            } catch (_: java.net.SocketException) {
                                break
                            }
                        socket.use {
                            val path = it.getInputStream().bufferedReader().readLine() ?: return@use
                            requests.add(path.substringBefore("?").substringAfterLast("/"))
                            it.getOutputStream()
                                .write(
                                    "HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                                        .toByteArray()
                                )
                        }
                    }
                }
            try {
                rule.setContent {
                    Box(Modifier.width(220.dp)) { Shelf(api, "", cards, focusFirst = true) {} }
                }
                rule.onNode(hasText("Movie 0") and hasClickAction()).assertIsFocused()
                rule.waitUntil(5000) { "4" in requests }
                org.junit.Assert.assertFalse("9" in requests)
            } finally {
                server.close()
                worker.join(1000)
            }
        }
    }

    @OptIn(ExperimentalFoundationApi::class)
    @Test
    fun remoteFocusAnimatesAcrossNonInteractiveContent() {
        val scroll = ScrollState(0)
        rule.setContent {
            CompositionLocalProvider(LocalBringIntoViewSpec provides RemoteScroll) {
                Column(Modifier.height(180.dp).verticalScroll(scroll)) {
                    Action("Start", Modifier.initialFocus()) {}
                    Spacer(Modifier.height(360.dp))
                    Action("End") {}
                }
            }
        }
        rule.onNodeWithText("Start").assertIsFocused()
        rule.mainClock.autoAdvance = false
        try {
            rule.onNodeWithText("Start").performKeyInput { pressKey(Key.DirectionDown) }
            rule.mainClock.advanceTimeBy(80)
            org.junit.Assert.assertTrue(
                "Scroll should be in progress: ${scroll.value}/${scroll.maxValue}",
                scroll.value in 1 until scroll.maxValue,
            )
        } finally {
            rule.mainClock.autoAdvance = true
        }
        rule.onNodeWithText("End").assertIsFocused().assertIsDisplayed()
        rule.onNodeWithText("End").performKeyInput { pressKey(Key.DirectionUp) }
        rule.onNodeWithText("Start").assertIsFocused().assertIsDisplayed()
    }

    @Test
    fun passwordLoginMovesDownToConnect() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        rule.setContent { PasswordLogin("http://127.0.0.1", {}, {}, {}) }
        val fields = rule.onAllNodes(hasSetTextAction())
        fields[0].assertIsFocused().performKeyInput { pressKey(Key.DirectionDown) }
        fields[1].assertIsFocused().performKeyInput { pressKey(Key.DirectionDown) }
        rule.onNodeWithText(context.getString(R.string.connect)).assertIsFocused()
    }

    @Test
    fun connectButtonKeepsItsLabelAndIsReachableFromAddress() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        rule.setContent { Connect {} }
        rule
            .onNodeWithContentDescription("Ferelix")
            .assertIsDisplayed()
            .assertWidthIsAtLeast(220.dp)
        rule
            .onNode(hasText(context.getString(R.string.server)) and !hasClickAction())
            .assertIsDisplayed()
        rule.onNode(hasSetTextAction()).assertDoesNotExist()
        rule.onNodeWithText(context.getString(R.string.manual)).performClick()
        val connect = rule.onNode(hasText(context.getString(R.string.connect)) and hasClickAction())
        connect.assertIsDisplayed().assertHasClickAction().assertHeightIsAtLeast(39.dp)
        rule.onNode(hasSetTextAction()).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionDown)
        }
        connect.assertIsFocused().assertIsDisplayed()
    }

    @Test
    fun detailActionsKeepPlayVisibleAndExpandOnlyFocusedSecondaryAction() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val api = Api(context, "http://127.0.0.1")
        val item = json("id" to 7, "kind" to "movie", "playable_file_id" to 9)
        rule.setContent { DetailActions(api, item, false, 0, true, {}, {}, refresh = {}) }
        val play = rule.onNodeWithText(context.getString(R.string.play))
        val save = rule.onNodeWithContentDescription(context.getString(R.string.save_title))
        val seen = rule.onNodeWithContentDescription(context.getString(R.string.mark_seen))
        val compact = save.fetchSemanticsNode().boundsInRoot.width
        fun assertExpanded(button: SemanticsNodeInteraction) {
            rule.waitForIdle()
            org.junit.Assert.assertTrue(
                button.assertIsFocused().fetchSemanticsNode().boundsInRoot.width > compact
            )
            rule.onAllNodes(isPopup()).assertCountEquals(0)
        }
        val playWidth = play.assertIsFocused().fetchSemanticsNode().boundsInRoot.width
        play.performKeyInput { pressKey(Key.DirectionRight) }
        assertExpanded(save)
        org.junit.Assert.assertEquals(
            playWidth,
            play.assertIsDisplayed().fetchSemanticsNode().boundsInRoot.width,
            1f,
        )
        save.performKeyInput { pressKey(Key.DirectionRight) }
        assertExpanded(seen)
        org.junit.Assert.assertEquals(compact, save.fetchSemanticsNode().boundsInRoot.width, 1f)
        seen.performKeyInput { pressKey(Key.DirectionRight) }
        val report = rule.onNodeWithContentDescription(context.getString(R.string.community_report))
        assertExpanded(report)
        play.assertIsDisplayed()
        report.performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNode(isDialog()).assertIsDisplayed()
        rule.onNodeWithText(context.getString(R.string.community_close)).assertIsFocused()
    }

    @Test
    fun releasingLongPressInEpisodeDialogDoesNotSelectDetails() {
        val instrumentation = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation()
        val context = instrumentation.targetContext
        val api = Api(context, "http://127.0.0.1")
        var navigated = false
        rule.setContent {
            Shelf(
                api,
                "",
                listOf(json("id" to 5, "kind" to "episode", "title" to "Pilot")),
                focusFirst = true,
            ) {
                navigated = true
            }
        }
        rule.onNode(hasText("Pilot") and hasClickAction()).assertIsFocused()
        // Deliver the release to the new dialog window, not the original Compose root.
        val down = android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN, android.view.KeyEvent.KEYCODE_DPAD_CENTER)
        val details = rule.onNodeWithText(context.getString(R.string.details))
        instrumentation.sendKeySync(down)
        try {
            rule.waitUntil(3000) { details.isDisplayed() }
            details.assertIsFocused()
            instrumentation.sendKeySync(android.view.KeyEvent.changeTimeRepeat(down, android.os.SystemClock.uptimeMillis(), 2))
        } finally {
            instrumentation.sendKeySync(android.view.KeyEvent.changeAction(down, android.view.KeyEvent.ACTION_UP))
        }
        details.assertIsFocused()
        org.junit.Assert.assertFalse(navigated)
        details.performKeyInput { pressKey(Key.DirectionCenter) }
        rule.runOnIdle { org.junit.Assert.assertTrue(navigated) }
    }

    @Test
    fun episodeAndDirectorLinksUseTheRealIdentifiers() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val episode =
            json(
                "kind" to "episode",
                "title" to "Pilot",
                "series_id" to 7,
                "series_preview" to json("title" to "Happy!"),
                "parent_id" to 28,
                "season_number" to 5,
                "episode_number" to 12,
                "credits" to
                    JsonArray(
                        listOf(
                            json(
                                "source" to "tmdb",
                                "id" to 32,
                                "name" to "Jane",
                                "job" to "Director",
                            )
                        )
                    ),
            )
        var target: Obj? = null
        rule.setContent { Column { DetailHeading(episode, null, false, {}, { target = it }) } }
        val series = rule.onNodeWithText("Happy!").assertIsDisplayed()
        val season = rule.onNodeWithText(context.getString(R.string.card_season) + " 5")
        val title = rule.onNodeWithText("Pilot").assertIsDisplayed().assertHasNoClickAction()
        val number = season.fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue(series.fetchSemanticsNode().boundsInRoot.bottom <= number.top)
        org.junit.Assert.assertTrue(number.bottom <= title.fetchSemanticsNode().boundsInRoot.top)
        if (isTelevision(context.resources.configuration.uiMode))
            series.requestFocus().performKeyInput { pressKey(Key.DirectionCenter) }
        else series.performTouchInput { click() }
        org.junit.Assert.assertEquals(28, target?.int("selected_season"))
        org.junit.Assert.assertEquals("item/7", target?.destination())
        rule.onNodeWithText("Jane").performClick()
        org.junit.Assert.assertEquals("person/32", target?.destination())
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
                "resume_active" to true,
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
        rule
            .onNodeWithText(context.resources.getQuantityString(R.plurals.minutes_left, 20, 20))
            .assertIsDisplayed()
        rule.onAllNodesWithText(releaseDate("2017-12-06", locale)).assertCountEquals(1)
        rule.onNodeWithText("1999").assertIsDisplayed()
        rule.onNodeWithText("2h16").assertIsDisplayed()
        rule.onAllNodesWithContentDescription("TMDB").assertCountEquals(1)
        rule
            .onNodeWithText(java.text.NumberFormat.getPercentInstance(locale).format(0.83))
            .assertIsDisplayed()
    }

    @Test
    fun preferenceMenuOpensOnSelectionAndRestoresFocus() {
        var selection by mutableIntStateOf(1)
        rule.setContent {
            PreferenceChoice("Intro", listOf("Ask", "Auto", "Off"), selection, initial = true) {
                selection = it
            }
        }
        val row = rule.onNodeWithText("Intro")
        row.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNode(isSelected() and hasAnyAncestor(isPopup())).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionDown)
            pressKey(Key.DirectionCenter)
        }
        rule.runOnIdle { org.junit.Assert.assertEquals(2, selection) }
        row.assertIsFocused()
        row.performClick()
        rule.onNode(hasText("Ask") and hasAnyAncestor(isPopup())).performClick()
        rule.runOnIdle { org.junit.Assert.assertEquals(0, selection) }
    }

    @Test
    fun openAndClosePreferencesFromAvatar() {
        val context =
            androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        var signedOut = false
        rule.setContent {
            var show by remember { mutableStateOf(false) }
            AccountButton(AccountMenu("Alex", null, { show = true }, { signedOut = true }))
            if (show) {
                val api = remember { Api(context, "http://127.0.0.1") }
                Settings(api, remember { Options(context) }) { show = false }
            }
        }
        val avatar = rule.onNodeWithContentDescription(context.getString(R.string.account_menu))
        avatar.requestFocus().performKeyInput { pressKey(Key.DirectionCenter) }
        val settings = rule.onNodeWithText(context.getString(R.string.settings))
        settings.assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNodeWithText("HEVC").assertDoesNotExist()
        // Wait for the offline retry row before navigating through the preferences.
        rule.waitUntil(5000) {
            rule.onNodeWithText(context.getString(R.string.segment_failure)).isDisplayed()
        }
        rule.onNodeWithText(context.getString(R.string.subtitles)).assertIsDisplayed()
        rule.onNodeWithText(context.getString(R.string.segment_settings)).assertIsDisplayed()
        rule.onNodeWithText(context.getString(R.string.this_device)).assertIsDisplayed()
        val mode = rule.onNodeWithText(context.getString(R.string.subtitle_mode))
        rule.onNodeWithText(context.getString(R.string.playback_settings)).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionDown)
        }
        mode.assertIsFocused().performKeyInput { pressKey(Key.DirectionRight) }
        rule.onNodeWithText(context.getString(R.string.segment_failure)).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionLeft)
        }
        mode.assertIsFocused().performKeyInput {
            repeat(3) { pressKey(Key.DirectionDown) }
        }
        rule.onNodeWithText(context.getString(R.string.privacy)).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionDown)
        }
        rule.onNodeWithText(context.getString(R.string.auto_login)).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionRight)
        }
        rule.onNodeWithText(context.getString(R.string.frame)).assertIsFocused().performKeyInput {
            pressKey(Key.DirectionDown)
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
    fun railOpensAtLeftEdgeAndRestoresFocus() {
        val ctx = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val home = ctx.getString(R.string.home)
        val library = json("id" to 4, "name" to "Anime", "library_type" to "tv_show", "icon" to "star")
        val routes = mutableListOf<String>()
        rule.setContent {
            CatalogueFrame("home", listOf(library), AccountMenu("Alex", null, {}, {}), { routes.add(it) }) {
                Row {
                    CatalogueButton("First", Modifier.initialFocus()) {}
                    CatalogueButton("Second") {}
                }
            }
        }
        fun press(key: Key) = rule.onNode(isFocused()).performKeyInput { pressKey(key) }
        val first = rule.onNodeWithText("First")
        val before = first.assertIsFocused().fetchSemanticsNode().boundsInRoot
        press(Key.DirectionRight)
        rule.onNodeWithText("Second").assertIsFocused()
        press(Key.DirectionLeft)
        first.assertIsFocused()
        rule.onNodeWithText(home).assertDoesNotExist()
        press(Key.DirectionLeft)
        rule.onNodeWithText(home).assertIsSelected().assertIsFocused()
        org.junit.Assert.assertEquals(before, first.fetchSemanticsNode().boundsInRoot)
        press(Key.DirectionDown)
        rule.onNodeWithText(ctx.getString(R.string.search)).assertIsFocused().assertIsNotSelected()
        press(Key.DirectionRight)
        first.assertIsFocused()
        rule.onNodeWithText(home).assertDoesNotExist()
        press(Key.DirectionLeft)
        repeat(3) { press(Key.DirectionDown) }
        rule.onNodeWithText("Anime").assertIsFocused()
        org.junit.Assert.assertTrue(routes.isEmpty())
        press(Key.DirectionCenter)
        org.junit.Assert.assertEquals(listOf("library/4/series"), routes)
        org.junit.Assert.assertEquals(Glyph.Star, library.libraryGlyph())
    }

    @Test
    fun railPinsLogoAndProfileWhenLibrariesScroll() {
        val ctx = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val libraries = (1..14).map { json("id" to it, "name" to "Library $it", "library_type" to "movie") }
        rule.setContent {
            CatalogueFrame("home", libraries, AccountMenu("Alex", null, {}, {}), {}) {
                CatalogueButton("First", Modifier.initialFocus()) {}
            }
        }
        val avatar = rule.onNodeWithContentDescription(ctx.getString(R.string.account_menu))
        val logo = rule.onNodeWithContentDescription("Ferelix")
        val bottom = avatar.assertIsDisplayed().fetchSemanticsNode().boundsInRoot
        val top = logo.assertIsDisplayed().fetchSemanticsNode().boundsInRoot.top
        rule.onNodeWithText("Alex").assertDoesNotExist()
        rule.onNodeWithText("First").performKeyInput { pressKey(Key.DirectionLeft) }
        rule.onNodeWithText("Alex").assertIsDisplayed()
        rule.onNodeWithText("Library 14").requestFocus().assertIsDisplayed()
        rule.onNodeWithText("Library 14").performKeyInput { pressKey(Key.DirectionDown) }
        avatar.assertIsFocused()
        org.junit.Assert.assertEquals(bottom, avatar.fetchSemanticsNode().boundsInRoot)
        org.junit.Assert.assertEquals(top, logo.fetchSemanticsNode().boundsInRoot.top, 1f)
        avatar.performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNodeWithText(ctx.getString(R.string.settings)).assertIsFocused().assertIsDisplayed()
        rule.onNodeWithText(ctx.getString(R.string.logout)).assertIsDisplayed()
    }

    @Test
    fun tvLibraryTabsOverlayThePreview() {
        val ctx = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation().targetContext
        val api = Api(ctx, "http://127.0.0.1")
        rule.setContent {
            Library(api, "test-overlay", "movie", {}, header = { error("Unexpected TV header") })
        }
        val tabs = rule.onNodeWithText(ctx.getString(R.string.recommended)).assertIsDisplayed()
        val bounds = tabs.fetchSemanticsNode().boundsInRoot
        val root = rule.onRoot().fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue(bounds.left > root.width / 2)
        org.junit.Assert.assertTrue(bounds.top < with(rule.density) { 24.dp.toPx() })
    }

    @Test
    fun libraryTabsKeepSelectionWhileMovingFocus() {
        rule.setContent {
            var active by remember { mutableIntStateOf(0) }
            Row {
                LibraryTab("Recommended", active == 0, Modifier.initialFocus()) { active = 0 }
                LibraryTab("Library", active == 1) { active = 1 }
            }
        }
        rule.onNodeWithText("Recommended").assertIsSelected().performKeyInput {
            pressKey(Key.DirectionRight)
        }
        rule.onNodeWithText("Library").assertIsFocused().assertIsNotSelected().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.onNodeWithText("Library").assertIsSelected()
        rule.onNodeWithText("Recommended").assertIsNotSelected()
    }

    @Test
    fun reselectingActiveSortForwardsTheRemoteClick() {
        rule.setContent {
            var ascending by remember { mutableStateOf(false) }
            ChoiceMenu(
                if (ascending) "Date ↑" else "Date ↓",
                null,
                listOf(0 to "Date", 1 to "Duration"),
                0,
                Modifier.initialFocus(),
                field = true,
                allowReselect = true,
            ) { if (it == 0) ascending = !ascending }
        }
        rule.onNodeWithText("Date ↓").assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNodeWithText("Date").assertIsFocused().performKeyInput { pressKey(Key.DirectionCenter) }
        rule.onNodeWithText("Date ↑").assertIsFocused()
    }

    @Test
    fun libraryFieldUsesTrackMenuAndReturnsFocusAfterSelection() {
        rule.setContent {
            val entries = listOf(0 to "All", 1 to "Unseen", 2 to "Seen")
            var selected by remember { mutableIntStateOf(0) }
            ChoiceMenu(
                entries[selected].second,
                null,
                entries,
                selected,
                Modifier.initialFocus(),
                field = true,
                menuWidth = 180.dp,
            ) {
                selected = it
            }
        }
        rule.onNodeWithText("All").assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.onNode(isPopup()).assertIsDisplayed()
        rule.onNode(hasAnyAncestor(isPopup()) and hasText("All")).performKeyInput {
            pressKey(Key.DirectionDown)
        }
        rule.onNodeWithText("Unseen").assertIsFocused().performKeyInput {
            pressKey(Key.DirectionCenter)
        }
        rule.onAllNodes(isPopup()).assertCountEquals(0)
        rule.onNodeWithText("Unseen").assertIsFocused()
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
