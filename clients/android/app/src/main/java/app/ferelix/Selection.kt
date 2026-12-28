package app.ferelix

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.Dialog
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

internal class TitleSelection {
    val ids = mutableStateListOf<Int>()
    var showActions by mutableStateOf(false)

    fun toggle(id: Int) {
        if (!ids.remove(id)) ids.add(id)
    }
}

private class SeriesStatuses {
    val visible = mutableStateListOf<Int>()
    val loaded = mutableStateMapOf<Int, String>()

    suspend fun collect(api: Api) {
        snapshotFlow { visible.distinct().filterNot(loaded::containsKey) }
            .collect { pending ->
                if (pending.isEmpty()) return@collect
                delay(300)
                val batch = pending.filter { it in visible }.take(8)
                if (batch.isEmpty()) return@collect
                val result =
                    try {
                        api.get("discovery/series-status?" + batch.joinToString("&") { "ids=$it" })
                    } catch (e: CancellationException) {
                        throw e
                    } catch (_: Exception) {
                        null
                    }
                batch.forEach { loaded[it] = result?.str(it.toString()).orEmpty() }
            }
    }
}

private val LocalStatuses = staticCompositionLocalOf<SeriesStatuses?> { null }

internal val LocalSelection = staticCompositionLocalOf<TitleSelection?> { null }

internal val LocalPlayTrailer = staticCompositionLocalOf<((Int) -> Unit)?> { null }

@Composable
internal fun SelectablePage(api: Api, playTrailer: (Int) -> Unit, body: @Composable () -> Unit) {
    val selection = remember { TitleSelection() }
    val statuses = remember(api) { SeriesStatuses() }
    LaunchedEffect(statuses) { statuses.collect(api) }
    CompositionLocalProvider(
        LocalSelection provides selection,
        LocalStatuses provides statuses,
        LocalPlayTrailer provides playTrailer,
    ) {
        Box(Modifier.fillMaxSize()) {
            SharedPosterResources(body)
            if (selection.ids.isNotEmpty()) {
                BackHandler { selection.ids.clear() }
                Text(
                    "${selection.ids.size} · " + tr(R.string.selection_hint),
                    Modifier.align(Alignment.BottomCenter)
                        .padding(10.dp)
                        .background(Blue, Corners)
                        .padding(10.dp, 6.dp),
                    color = Color.White,
                    fontSize = 13.sp,
                )
                if (selection.showActions) SelectionActions(api, selection)
            }
        }
    }
}

@Composable
private fun SelectionActions(api: Api, selection: TitleSelection) {
    val scope = rememberCoroutineScope()
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf(false) }
    var preview by remember { mutableStateOf(emptyList<Obj>()) }
    var watched by remember { mutableStateOf(false) }
    fun close() {
        if (!busy) selection.showActions = false
    }
    fun submit(value: Boolean) {
        if (busy) return
        busy = true
        watched = value
        error = false
        scope.launch {
            try {
                val batches = selection.ids.chunked(100)
                val checking = preview.isEmpty()
                val results = batches.mapIndexed { i, ids ->
                    api.call(
                            "items/selection/watch-state",
                            json(
                                "item_ids" to JsonArray(ids.map { JsonPrimitive(it) }),
                                "watched" to value,
                                "preview" to checking,
                                "revision_token" to preview.getOrNull(i)?.str("revision_token"),
                            ),
                        )
                        .jsonObject
                }
                if (checking) preview = results
                else {
                    selection.ids.clear()
                    selection.showActions = false
                    api.catalogueRevision++
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                error = true
                preview = emptyList()
                api.catalogueRevision++
            } finally {
                busy = false
            }
        }
    }
    Dialog(onDismissRequest = ::close) {
        Column(
            Modifier.remoteConfirm().width(360.dp).background(Panel, Corners).padding(18.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            if (error) Text(tr(R.string.retry_message))
            if (preview.isEmpty()) {
                CatalogueButton(tr(R.string.mark_seen), Modifier.initialFocus(), Glyph.Seen) {
                    submit(true)
                }
                CatalogueButton(tr(R.string.mark_unseen), icon = Glyph.Restart) { submit(false) }
                CatalogueButton(tr(R.string.clear_selection)) {
                    if (!busy) {
                        selection.ids.clear()
                        close()
                    }
                }
            } else {
                val count = preview.sumOf { it.int("count") ?: 0 }
                Text(tr(if (watched) R.string.mark_seen else R.string.mark_unseen))
                Text(pluralStringResource(R.plurals.confirm_change, count, count))
                CatalogueButton(tr(R.string.cancel), Modifier.initialFocus(), onClick = ::close)
                CatalogueButton(tr(R.string.confirm)) { submit(watched) }
            }
            if (busy) LinearProgressIndicator()
        }
    }
}

@Composable
internal fun StatusRibbon(item: Obj, reserveCheck: Boolean = false) {
    if (item.str("kind") != "series") return
    val status =
        item.str("series_status").ifBlank {
            val id = item.int("tmdb_id") ?: return
            val statuses = LocalStatuses.current ?: return
            DisposableEffect(id, statuses) {
                statuses.visible.add(id)
                onDispose { statuses.visible.remove(id) }
            }
            statuses.loaded[id].orEmpty()
        }
    val label =
        when (status) {
            "airing" -> R.string.airing
            "returning" -> R.string.returning
            "ended" -> R.string.ended
            "canceled" -> R.string.canceled
            "production" -> R.string.production
            "planned" -> R.string.planned
            "pilot" -> R.string.pilot
            else -> return
        }
    Text(
        tr(label).uppercase(),
        Modifier.fillMaxWidth()
            .background(Color.Black.copy(.74f))
            .padding(end = if (reserveCheck) 33.dp else 0.dp)
            .padding(horizontal = 4.dp, vertical = 5.dp),
        textAlign = androidx.compose.ui.text.style.TextAlign.Center,
        lineHeight = 14.sp,
        autoSize = TextAutoSize.StepBased(minFontSize = 7.sp, maxFontSize = 11.sp, stepSize = 0.5.sp),
        fontWeight = FontWeight.Bold,
        softWrap = false,
        maxLines = 1,
    )
}
