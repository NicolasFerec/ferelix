package com.ferelix.tv

import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.gestures.LocalBringIntoViewSpec
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test

@OptIn(ExperimentalFoundationApi::class, ExperimentalTestApi::class)
class TopScrollTest {
    @get:Rule val rule = createComposeRule()

    @Test fun returningToMoreRevealsThePersonHeading() = biography(110, true)

    @Test fun longBiographyKeepsTheFocusedButtonVisible() = biography(300, false)

    private fun biography(height: Int, fits: Boolean) {
        val grid = LazyGridState(2)
        rule.setContent {
            CompositionLocalProvider(LocalBringIntoViewSpec provides RemoteScroll) {
                LazyVerticalGrid(
                    GridCells.Fixed(1),
                    Modifier.height(220.dp).revealTopOnFocus(grid),
                    state = grid,
                    contentPadding = PaddingValues(10.dp),
                ) {
                    item {
                        Column {
                            Spacer(Modifier.height(height.dp))
                            Action("More") {}
                        }
                    }
                    item { Spacer(Modifier.height(120.dp)) }
                    item { Action("Movie", Modifier.initialFocus()) {} }
                }
            }
        }
        rule.onNodeWithText("Movie").assertIsFocused().performKeyInput { pressKey(Key.DirectionUp) }
        rule.onNodeWithText("More").assertIsFocused().assertIsDisplayed()
        rule.runOnIdle {
            assertEquals(0, grid.firstVisibleItemIndex)
            if (fits) assertEquals(0, grid.firstVisibleItemScrollOffset)
            else
                assertTrue(
                    grid.firstVisibleItemScrollOffset in 1..grid.layoutInfo.viewportSize.height
                )
        }
    }

    @Test
    fun firstPosterRowRevealsIntroWithoutStoppingOnOtherRows() {
        val grid = LazyGridState(6)
        rule.setContent {
            CompositionLocalProvider(LocalBringIntoViewSpec provides RemoteScroll) {
                LazyVerticalGrid(
                    GridCells.Fixed(2),
                    Modifier.height(220.dp).revealTopOnFocus(grid, firstControl = 2),
                    state = grid,
                ) {
                    item(span = { GridItemSpan(maxLineSpan) }) { Spacer(Modifier.height(110.dp)) }
                    item(span = { GridItemSpan(maxLineSpan) }) { Spacer(Modifier.height(40.dp)) }
                    items(6) { index ->
                        Column(Modifier.height(100.dp)) {
                            Action(
                                "Film $index",
                                if (index == 5) Modifier.initialFocus() else Modifier,
                            ) {}
                        }
                    }
                }
            }
        }
        rule.onNodeWithText("Film 5").assertIsFocused().performKeyInput {
            pressKey(Key.DirectionUp)
        }
        rule.onNodeWithText("Film 3").assertIsFocused().assertIsDisplayed()
        rule.runOnIdle { assertTrue(grid.canScrollBackward) }
        rule.onNodeWithText("Film 3").performKeyInput { pressKey(Key.DirectionUp) }
        rule.onNodeWithText("Film 1").assertIsFocused().assertIsDisplayed()
        rule.runOnIdle { assertFalse(grid.canScrollBackward) }
    }

    @Test
    fun firstControlAfterSeparateHeadingRestoresTheWholeList() {
        val list = LazyListState(3)
        rule.setContent {
            CompositionLocalProvider(LocalBringIntoViewSpec provides RemoteScroll) {
                LazyColumn(
                    Modifier.height(220.dp).revealTopOnFocus(list, firstControl = 1),
                    state = list,
                ) {
                    item { Spacer(Modifier.height(100.dp)) }
                    item { Action("Sort") {} }
                    item { Spacer(Modifier.height(170.dp)) }
                    item { Action("Last", Modifier.initialFocus()) {} }
                }
            }
        }
        rule.onNodeWithText("Last").assertIsFocused().performKeyInput { pressKey(Key.DirectionUp) }
        rule.onNodeWithText("Sort").assertIsFocused().assertIsDisplayed()
        rule.runOnIdle { assertFalse(list.canScrollBackward) }
    }
}
