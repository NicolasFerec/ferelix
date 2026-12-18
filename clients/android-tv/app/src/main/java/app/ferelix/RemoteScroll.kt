package app.ferelix

import androidx.compose.animation.core.spring
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.gestures.BringIntoViewSpec
import androidx.compose.foundation.gestures.ScrollableState
import androidx.compose.foundation.gestures.animateScrollBy
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.foundation.onFocusedBoundsChanged
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.LayoutCoordinates
import androidx.compose.ui.layout.onGloballyPositioned
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch

// Let Compose retarget the running animation when a D-pad key repeats.
@OptIn(ExperimentalFoundationApi::class)
internal object RemoteScroll : BringIntoViewSpec {
    // The pinned Foundation version still reads this spec in ContentInViewNode.
    @Suppress("OVERRIDE_DEPRECATION")
    override val scrollAnimationSpec = spring<Float>(stiffness = 480f, dampingRatio = 1f)

    override fun calculateScrollDistance(offset: Float, size: Float, containerSize: Float): Float {
        // Keep visible controls stationary. Leave room for the enlarged focused poster.
        if (size >= containerSize) return super.calculateScrollDistance(offset, size, containerSize)
        val space = containerSize - size
        val inset = minOf(containerSize * .04f, space / 2)
        return offset - offset.coerceIn(inset, space - inset)
    }
}

// A focus move normally reveals only the control, leaving any heading above it clipped.
// Use the actual focused bounds (including nested rows), not the height of the whole item.
@Composable
internal fun Modifier.revealTopOnFocus(state: LazyListState, firstControl: Int = 0): Modifier =
    revealTopOnFocus(state) { y ->
        val layout = state.layoutInfo
        val row = layout.visibleItemsInfo.firstOrNull { it.index == firstControl }
        row != null && y + layout.viewportStartOffset in row.offset until row.offset + row.size
    }

@Composable
internal fun Modifier.revealTopOnFocus(state: LazyGridState, firstControl: Int = 0): Modifier =
    revealTopOnFocus(state) { y ->
        val layout = state.layoutInfo
        val row = layout.visibleItemsInfo.firstOrNull { it.index == firstControl }
        row != null &&
            y + layout.viewportStartOffset in row.offset.y until row.offset.y + row.size.height
    }

private class FocusViewport {
    var viewport: LayoutCoordinates? = null
    var target: LayoutCoordinates? = null
    var animation: Job? = null
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun Modifier.revealTopOnFocus(
    state: ScrollableState,
    firstRow: (Int) -> Boolean,
): Modifier {
    val scope = rememberCoroutineScope()
    val focus = remember(state) { FocusViewport() }
    return onGloballyPositioned { focus.viewport = it }
        .onFocusedBoundsChanged { target ->
            if (target === focus.target) return@onFocusedBoundsChanged
            focus.target = target
            focus.animation?.cancel()
            if (target == null || !state.canScrollBackward) return@onFocusedBoundsChanged
            focus.animation = scope.launch {
                // Let the framework handle the focus change before extending its scroll.
                withFrameNanos {}
                val viewport = focus.viewport ?: return@launch
                if (!target.isAttached || !viewport.isAttached) return@launch
                val rect = viewport.localBoundingBoxOf(target, clipBounds = false)
                if (!firstRow(rect.center.y.toInt())) return@launch
                val room = viewport.size.height * .96f - rect.bottom
                if (room > 0) state.animateScrollBy(-room, RemoteScroll.scrollAnimationSpec)
            }
        }
}

// A held D-pad key repeats every 50 ms on Android TV. Starting a new focus
// search that often outruns row composition and the scroll animation.
internal class GridRepeats {
    private var direction = 0
    private var lastMove = 0L

    fun consume(key: Int, repeat: Int, time: Long): Boolean {
        if (repeat > 0 && key == direction && time - lastMove < 185) return true
        direction = key
        lastMove = time
        return false
    }
}
