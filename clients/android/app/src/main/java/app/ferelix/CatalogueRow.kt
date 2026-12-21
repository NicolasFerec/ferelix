package app.ferelix

import androidx.compose.foundation.gestures.ScrollableState
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.rememberScrollable2DState
import androidx.compose.foundation.gestures.scrollable2D
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.nestedscroll.NestedScrollConnection
import androidx.compose.ui.input.nestedscroll.NestedScrollSource
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.Velocity
import androidx.compose.ui.unit.dp
import kotlin.math.abs

// A blocked row consumes no horizontal distance, so dragging against an edge
// leaves the page free to scroll. Once locked, keep the same axis through release.
internal class RowDirectionLock(private val thresholdPx: Float) : NestedScrollConnection {
    private var travel = Offset.Zero
    private var locked = false

    fun reset() {
        travel = Offset.Zero
        locked = false
    }

    override fun onPostScroll(
        consumed: Offset,
        available: Offset,
        source: NestedScrollSource,
    ): Offset {
        if (source != NestedScrollSource.UserInput) return Offset.Zero
        if (!locked) {
            travel += Offset(consumed.x, available.y)
            val horizontal = abs(travel.x)
            locked = horizontal >= thresholdPx && horizontal >= 1.5f * abs(travel.y)
        }
        return if (locked) Offset(0f, available.y) else Offset.Zero
    }

    override suspend fun onPreFling(available: Velocity): Velocity {
        val blocked = if (locked) Velocity(0f, available.y) else Velocity.Zero
        reset()
        return blocked
    }
}

@Composable
internal fun Modifier.panRow(state: ScrollableState): Modifier {
    val direction = if (LocalLayoutDirection.current == LayoutDirection.Rtl) 1f else -1f
    val pan = rememberScrollable2DState { delta ->
        Offset(state.dispatchRawDelta(delta.x * direction) * direction, 0f)
    }
    val threshold = with(LocalDensity.current) { 12.dp.toPx() }
    val lock = remember(state, threshold) { RowDirectionLock(threshold) }
    return pointerInput(lock) {
            // Reset even if the previous drag was cancelled without a fling.
            awaitEachGesture {
                awaitFirstDown(requireUnconsumed = false, pass = PointerEventPass.Initial)
                lock.reset()
            }
        }
        .nestedScroll(lock)
        .scrollable2D(pan)
}

@Composable
internal fun CatalogueRow(
    modifier: Modifier,
    state: LazyListState = rememberLazyListState(),
    horizontalArrangement: Arrangement.Horizontal,
    contentPadding: PaddingValues = PaddingValues(0.dp),
    content: LazyListScope.() -> Unit,
) {
    val touch = mobile()
    LazyRow(
        modifier = if (touch) modifier.panRow(state) else modifier,
        state = state,
        userScrollEnabled = !touch,
        horizontalArrangement = horizontalArrangement,
        contentPadding = contentPadding,
        content = content,
    )
}
