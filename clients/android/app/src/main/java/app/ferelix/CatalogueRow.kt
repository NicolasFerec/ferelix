package app.ferelix

import androidx.compose.foundation.gestures.ScrollableState
import androidx.compose.foundation.gestures.rememberScrollable2DState
import androidx.compose.foundation.gestures.scrollable2D
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp

// Keep the full gesture in one detector. Consume only the horizontal distance that
// the row can travel. Compose forwards the vertical remainder to the enclosing page.
@Composable
internal fun Modifier.panRow(state: ScrollableState): Modifier {
    val direction = if (LocalLayoutDirection.current == LayoutDirection.Rtl) 1f else -1f
    val pan = rememberScrollable2DState { delta ->
        Offset(state.dispatchRawDelta(delta.x * direction) * direction, 0f)
    }
    return scrollable2D(pan)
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
