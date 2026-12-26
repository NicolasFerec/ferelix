package app.ferelix

import android.view.KeyEvent
import androidx.compose.animation.*
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.gestures.BringIntoViewSpec
import androidx.compose.foundation.gestures.LocalBringIntoViewSpec
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.foundation.background
import androidx.compose.foundation.focusGroup
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.compose.AsyncImage
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

private val previewPadding = PaddingValues(top = 12.dp, bottom = 32.dp)

typealias PreviewPlay = (item: Int, file: Int, positionMs: Long) -> Unit

internal class PreviewFocus(val restoreOnEntry: Boolean = true, val activate: () -> Unit = {}) {
    var selected by mutableStateOf<String?>(null)
    var active by mutableStateOf(restoreOnEntry)
    val actions = FocusRequester()
    var poster by mutableStateOf<FocusRequester?>(null)
}

@Composable
internal fun Modifier.previewFocus(card: Obj, preview: PreviewFocus): Modifier {
    val requester = remember { FocusRequester() }
    DisposableEffect(preview, requester) {
        onDispose { if (preview.poster === requester) preview.poster = null }
    }
    return focusRequester(requester)
        .onFocusChanged {
            if (it.isFocused) {
                preview.activate()
                preview.selected = card.destination()
                preview.poster = requester
            }
        }
        .onPreviewKeyEvent {
            val event = it.nativeKeyEvent
            if (preview.active && event.keyCode == KeyEvent.KEYCODE_MENU && event.action == KeyEvent.ACTION_DOWN) {
                preview.actions.requestFocus()
                true
            } else false
        }
}

// Vertical focus scrolling would fight the expanding shelf and clip its synopsis.
// Keep the usual bring-into-view behaviour inside each horizontal row.
@OptIn(ExperimentalFoundationApi::class)
private object ShelfScroll : BringIntoViewSpec {
    override fun calculateScrollDistance(offset: Float, size: Float, containerSize: Float) = 0f
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
internal fun CatalogueShelves(
    api: Api,
    shelves: List<ShelfData>,
    state: LazyListState,
    padding: PaddingValues,
    play: PreviewPlay,
    open: (Obj) -> Unit,
    content: @Composable (ShelfData, PreviewFocus?) -> Unit,
) {
    if (mobile()) {
        LazyColumn(
            Modifier.fillMaxSize().revealTopOnFocus(state),
            state = state,
            contentPadding = padding,
            verticalArrangement = shelfRowSpacing,
        ) {
            items(shelves, key = { it.key }) { row -> content(row, null) }
        }
        return
    }

    var selected by rememberSaveable { mutableStateOf<String?>(null) }
    val active = shelves.firstOrNull { it.key == selected }?.key ?: shelves.firstOrNull()?.key
    val cache = remember(api, shelves) { mutableMapOf<String, Obj>() }
    LaunchedEffect(active) {
        if (selected == null) return@LaunchedEffect
        val index = shelves.indexOfFirst { it.key == active }
        if (index >= 0) state.animateScrollToItem(index)
    }
    val horizontalScroll = LocalBringIntoViewSpec.current
    val artworkHeight = (libraryCardWidth() - 6.dp) / PosterAspect
    BoxWithConstraints(Modifier.fillMaxSize()) {
        // Reserve the heading, card labels and padding, including when library tabs are present.
        val height = (maxHeight - artworkHeight - 114.dp).coerceIn(118.dp, 245.dp)
        CompositionLocalProvider(LocalBringIntoViewSpec provides ShelfScroll) {
            LazyColumn(
                Modifier.fillMaxSize(),
                state = state,
                contentPadding = previewPadding,
                verticalArrangement = shelfRowSpacing,
            ) {
                items(shelves, key = { it.key }) { row ->
                    val visible = active == row.key
                    val focus = remember(row.key) { PreviewFocus(visible) { selected = row.key } }
                    SideEffect { focus.active = visible }
                    Column {
                        androidx.compose.animation.AnimatedVisibility(
                            visible = visible,
                            enter = expandVertically(tween(240), expandFrom = Alignment.Bottom) + fadeIn(tween(125, 95)),
                            exit = shrinkVertically(tween(240), shrinkTowards = Alignment.Bottom) + fadeOut(tween(100)),
                        ) {
                            Column(Modifier.focusProperties { if (!visible) canFocus = false }) {
                                TvCataloguePreview(api, row.cards, focus, cache, height, play, open)
                                Spacer(Modifier.height(5.dp))
                            }
                        }
                        CompositionLocalProvider(LocalBringIntoViewSpec provides horizontalScroll) {
                            content(row, focus)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun TvCataloguePreview(
    api: Api,
    cards: List<Obj>,
    focus: PreviewFocus,
    cache: MutableMap<String, Obj>,
    height: Dp,
    play: PreviewPlay,
    open: (Obj) -> Unit,
) {
    val selected = focus.selected
    val card = selected?.let { route -> cards.firstOrNull { it.destination() == route } }
        ?: cards.firstOrNull() ?: return
    val route = card.destination()
    val isFile = "file_name" in card
    var details by remember(api, card) { mutableStateOf<Obj?>(cache[route]) }
    var continuation by remember(api, card) { mutableStateOf<Obj?>(null) }
    LaunchedEffect(api, card) {
        delay(160)
        try {
            val item = details ?: when {
                route.startsWith("item/") -> api.get("items/${route.substringAfter('/')}")
                route.startsWith("remote/") -> {
                    val parts = route.split('/')
                    api.remoteTitle(parts[1], parts[2].toInt())
                }
                else -> return@LaunchedEffect
            }
            if (route !in cache && cache.size >= 24) cache.remove(cache.keys.first())
            cache[route] = item
            details = item
            if (item.isContainer && item.str("remote") != "true" && item.str("availability") == "available")
                continuation = api.get("items/${item.int("id")}/continuation?mode=continue")
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            // The poster still opens its detail page when metadata cannot be loaded.
        }
    }
    val item = details ?: card
    val target = card.previewPlayback(continuation)
    PreviewPanel(api, card, item, focus, target, isFile, play, open, height)
}

// Use the card for playback so a cached synopsis cannot restore an older position or edition.
internal fun Obj.previewPlayback(continuation: Obj?): DetailPlayback? {
    if ("file_name" in this) return playbackTarget(null, true)
    if (str("remote") == "true" || str("availability") != "available") return null
    if (isContainer) return playbackTarget(continuation)
    // An unstarted episode can still have a nonzero offset in a shared file.
    val file = int("playable_file_id") ?: return null
    return DetailPlayback(this, file, (num("position_seconds") * 1000).toLong())
}

@Composable
internal fun PreviewPanel(
    api: Api,
    card: Obj,
    item: Obj,
    focus: PreviewFocus,
    target: DetailPlayback?,
    isFile: Boolean,
    play: PreviewPlay,
    open: (Obj) -> Unit,
    height: Dp,
) {
    val info = card.posterInfo(true)
    val backdrop = item.str("backdrop_url").ifBlank { info.url }
    val title = item.obj("series_preview")?.str("title").orEmpty().ifBlank { info.title }
    val episode = item.str("kind") == "episode"
    val season = item.int("season_number")
    val runtime = when {
        isFile -> card.num("duration")
        item.isContainer -> target?.item?.num("duration_seconds") ?: 0.0
        else -> item.num("duration_seconds")
    }
    val metadata = listOf(
        if (episode && season != null) stringResource(
            R.string.card_season_episode, season, item.str("episode_number")
        ) else item.str("year"),
        runtimeLabel(runtime),
        if (episode && title != item.str("title")) item.str("title")
        else item.list("genres").take(3).joinToString(", ") { it.str("name") },
        item.str("age_rating"),
    ).filter { it.isNotBlank() }.joinToString("   ·   ")
    val compact = height < 150.dp
    Box(Modifier.fillMaxWidth().height(height).background(Night)) {
        if (backdrop.isNotBlank()) {
            Box(Modifier.align(Alignment.CenterEnd).fillMaxHeight().fillMaxWidth(.62f)) {
                AsyncImage(api.art(backdrop), null, Modifier.fillMaxSize(), contentScale = ContentScale.Crop)
                Spacer(Modifier.matchParentSize().background(Brush.horizontalGradient(
                    0f to Night, .31f to Night.copy(alpha = .85f), .78f to Color.Transparent
                )).background(Brush.verticalGradient(0f to Color.Transparent, .7f to Color.Transparent, 1f to Night)))
            }
        }
        Column(
            Modifier.align(Alignment.CenterStart).fillMaxWidth(.61f).padding(start = 34.dp),
            verticalArrangement = Arrangement.spacedBy(if (compact) 3.dp else 6.dp),
        ) {
            Text(title, fontSize = if (compact) 21.sp else 26.sp, lineHeight = if (compact) 24.sp else 30.sp, fontWeight = FontWeight.Bold,
                maxLines = 1, overflow = TextOverflow.Ellipsis, color = Color.White)
            if (metadata.isNotBlank()) Text(metadata, fontSize = 13.sp, lineHeight = 17.sp,
                color = Color(0xffcbd5e1), maxLines = 1, overflow = TextOverflow.Ellipsis)
            val summary = item.str("overview").ifBlank { item.str("tagline") }
            if (summary.isNotBlank()) Text(summary, Modifier.weight(1f, fill = false),
                fontSize = if (compact) 13.sp else 14.sp, lineHeight = if (compact) 16.sp else 18.sp, color = Color(0xffe2e8f0),
                maxLines = 5, overflow = TextOverflow.Ellipsis)
            Row(
                Modifier.focusProperties {
                    onEnter = { focus.actions.requestFocus() }
                }.focusGroup(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                val downToPoster = Modifier.focusProperties {
                    down = focus.poster ?: FocusRequester.Default
                }
                CatalogueButton(
                    if (target == null) tr(R.string.details) else tr(item.playLabel(target.item.str("resume_active") == "true" || (isFile && target.positionMs > 0))),
                    modifier = downToPoster.focusRequester(focus.actions),
                    icon = if (target == null) Glyph.Info else Glyph.Play,
                    primary = true,
                ) {
                    if (target == null) open(card)
                    else play(
                        if (isFile) card.int("item_id") ?: 0 else target.item.int("id")!!,
                        target.fileId,
                        target.positionMs,
                    )
                }
                item.obj("trailer")?.let { clip ->
                    CatalogueButton(tr(R.string.trailer), downToPoster, icon = Glyph.Trailer) {
                        api.openTrailer(clip) { play(0, it, 0) }
                    }
                }
            }
        }
    }
}
