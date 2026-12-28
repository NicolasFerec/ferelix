package app.ferelix

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.LazyGridState
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.BitmapImage
import coil3.imageLoader
import coil3.request.ImageRequest
import coil3.size.Precision
import coil3.size.Scale
import kotlin.math.roundToInt
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit

internal class GridEntry(val item: Obj) {
    val info = item.posterInfo()
    var bitmap by mutableStateOf<ImageBitmap?>(null)
    var failed by mutableStateOf(false)
}

// Visible cards first, then two rows in the scroll direction and one behind.
internal fun gridWindow(first: Int, last: Int, count: Int, backwards: Boolean, columns: Int): List<Int> {
    if (first < 0 || last < first || first >= count) return emptyList()
    val ahead = (last + 1) until minOf(count, last + 1 + columns * (if (backwards) 1 else 2))
    val behind = (first - 1) downTo maxOf(0, first - columns * (if (backwards) 2 else 1))
    return (first..minOf(last, count - 1)) +
        (if (backwards) behind else ahead) +
        (if (backwards) ahead else behind)
}

private data class Window(
    val first: Int,
    val last: Int,
    val count: Int,
    val backward: Boolean,
    val columns: Int,
    val width: Int,
)

@Composable
internal fun GridArtwork(
    api: Api,
    state: LazyGridState,
    pages: Map<Int, List<GridEntry>>,
    pageSize: Int,
) {
    val padding = with(LocalDensity.current) { 2 * 3.dp.roundToPx() }
    LaunchedEffect(api, state, padding, pages) {
        val pending = mutableMapOf<GridEntry, Job>()
        val permits = Semaphore(3)
        var currentWidth = 0
        val window by
            derivedStateOf(structuralEqualityPolicy()) {
                val layout = state.layoutInfo
                val visible = layout.visibleItemsInfo
                val start = visible.firstOrNull()
                if (start == null) null
                else
                    Window(
                        start.index,
                        visible.last().index,
                        layout.totalItemsCount,
                        state.lastScrolledBackward,
                        layout.maxSpan,
                        start.size.width - padding,
                    )
            }
        try {
            snapshotFlow { window to pages.toMap() }
                .collect { (w, data) ->
                    val width = w?.width ?: 0
                    val entries =
                        if (w == null) emptyList()
                        else
                            gridWindow(w.first, w.last, w.count, w.backward, w.columns).mapNotNull {
                                data[it / pageSize]?.getOrNull(it % pageSize)
                            }
                    for (entry in pending.keys.toList()) if (
                        width != currentWidth || entry !in entries
                    ) {
                        pending.remove(entry)?.cancel()
                        entry.bitmap = null
                    }
                    currentWidth = width
                    if (width <= 0) return@collect
                    for (entry in entries) {
                        if (entry in pending) continue
                        pending[entry] = launch {
                            val image = permits.withPermit {
                                withContext(Dispatchers.IO) { loadGridImage(api, entry, width) }
                            }
                            entry.bitmap = image
                            entry.failed = image == null
                        }
                    }
                }
        } finally {
            pending.forEach { (entry, job) ->
                job.cancel()
                entry.bitmap = null
            }
        }
    }
}

private suspend fun loadGridImage(api: Api, entry: GridEntry, width: Int): ImageBitmap? {
    val info = entry.info
    val path = entry.item.cardPath(info, width)
    val url =
        try {
            api.art(path) ?: return null
        } catch (_: IllegalArgumentException) {
            return null
        }
    val request =
        ImageRequest.Builder(api.context)
            .data(url)
            .size(width, (width / info.aspect).roundToInt())
            .scale(Scale.FILL)
            .precision(Precision.EXACT)
    // Artwork hashes change on edits. Keep the cache scoped to the paired account across token
    // renewals.
    if (path.startsWith("/api/v1/") && "?v=" in path) {
        val key = api.sessionId + ":" + path
        request.memoryCacheKey(key).diskCacheKey(key)
    }
    val image =
        api.context.imageLoader.execute(request.build()).image as? BitmapImage ?: return null
    return image.bitmap.asImageBitmap()
}

@Composable
internal fun GridImage(entry: GridEntry) {
    // Reading the bitmap during draw avoids composing and measuring the card on each arrival.
    Spacer(
        Modifier.fillMaxSize().drawBehind {
            val image = entry.bitmap
            if (image == null) {
                drawRect(Panel)
                return@drawBehind
            }
            val scale = maxOf(size.width / image.width, size.height / image.height)
            val width = (image.width * scale).roundToInt()
            val height = (image.height * scale).roundToInt()
            drawImage(
                image,
                dstOffset =
                    IntOffset(
                        (size.width.roundToInt() - width) / 2,
                        (size.height.roundToInt() - height) / 2,
                    ),
                dstSize = IntSize(width, height),
            )
        }
    )
    if (entry.failed)
        Text(
            entry.info.title,
            Modifier.padding(10.dp),
            fontSize = 14.sp,
            maxLines = 4,
            color = Muted,
        )
}
