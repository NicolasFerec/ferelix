package app.ferelix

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
import androidx.compose.foundation.clickable
import androidx.compose.material3.LocalTextStyle
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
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

internal val previewPadding = PaddingValues(top = 12.dp, bottom = 32.dp)
internal val previewGap = 5.dp

@Composable
internal fun previewHeight(available: Dp): Dp {
    val artwork = (libraryCardWidth() - 6.dp) / PosterAspect
    // Reserve six synopsis lines without moving the shelf as the selection changes.
    return (available - artwork - 114.dp).coerceIn(118.dp, 200.dp)
}

internal class PreviewFocus(val restoreOnEntry: Boolean, val activate: () -> Unit) {
    var returnTo = FocusRequester.Default
    var openCard: (Obj) -> Unit = {}
    var selected by mutableStateOf<String?>(null)
}

@Composable
internal fun Modifier.previewFocus(card: Obj?, preview: PreviewFocus): Modifier {
    val poster = remember { FocusRequester() }
    DisposableEffect(preview, poster) {
        onDispose { if (preview.returnTo === poster) preview.returnTo = FocusRequester.Default }
    }
    return focusRequester(poster).onFocusChanged {
        if (it.isFocused) {
            preview.returnTo = poster
            preview.selected = card?.destination() ?: MORE_CARD
            preview.activate()
        }
    }
}

internal const val MORE_CARD = "more"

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
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val height = previewHeight(maxHeight)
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
                    Column {
                        androidx.compose.animation.AnimatedVisibility(
                            visible = visible,
                            enter = expandVertically(tween(240), expandFrom = Alignment.Bottom) + fadeIn(tween(125, 95)),
                            exit = shrinkVertically(tween(240), shrinkTowards = Alignment.Bottom) + fadeOut(tween(100)),
                        ) {
                            Column {
                                TvCataloguePreview(api, row, focus, cache, height)
                                Spacer(Modifier.height(previewGap))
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
internal fun PreviewSkeleton(height: Dp) {
    Row(
        Modifier.fillMaxWidth().height(height).padding(horizontal = 34.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(32.dp),
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Block(Modifier.fillMaxWidth(.56f).height(23.dp))
            Block(Modifier.fillMaxWidth(.4f).height(12.dp))
            Spacer(Modifier.height(2.dp))
            for (width in listOf(.98f, .9f, .68f)) Block(Modifier.fillMaxWidth(width).height(10.dp))
        }
        Block(Modifier.fillMaxWidth(.38f).fillMaxHeight(.94f))
    }
}

@Composable
private fun TvCataloguePreview(
    api: Api,
    row: ShelfData,
    focus: PreviewFocus,
    cache: MutableMap<String, Obj>,
    height: Dp,
) {
    // Keep the previous frame during quick D-pad repeats. Only load a settled selection.
    var route by remember(row.key) { mutableStateOf(focus.selected) }
    LaunchedEffect(focus.selected) {
        val target = focus.selected
        if (route != target) delay(130)
        route = target
    }
    if (route == MORE_CARD && row.browse != null) {
        Column(Modifier.fillMaxWidth().height(height).padding(start = 34.dp),
            verticalArrangement = Arrangement.Center) {
            Text(row.name, fontSize = 26.sp, fontWeight = FontWeight.Bold, maxLines = 2,
                overflow = TextOverflow.Ellipsis)
            Text(tr(R.string.more_text), color = Muted)
        }
        return
    }
    val card = row.cards.firstOrNull { it.destination() == route } ?: row.cards.firstOrNull() ?: return
    val key = card.destination()
    var details by remember(api, card) { mutableStateOf(cache[key]) }
    LaunchedEffect(api, card) {
        if (details != null) return@LaunchedEffect
        val item = try {
            when {
                key.startsWith("item/") -> api.get("items/${key.substringAfter('/')}")
                key.startsWith("remote/") -> {
                    val parts = key.split('/')
                    api.remoteTitle(parts[1], parts[2].toInt())
                }
                else -> card
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            details = card
            return@LaunchedEffect
        }
        if (key !in cache && cache.size >= 24) cache.remove(cache.keys.first())
        cache[key] = item
        details = item
    }
    val item = details
    if (item == null) PreviewSkeleton(height)
    else PreviewPanel(api, card, item, height, focus.takeIf { route == focus.selected })
}

@Composable
internal fun PreviewPanel(api: Api, card: Obj, item: Obj, height: Dp, focus: PreviewFocus? = null) {
    val info = card.posterInfo(true)
    val backdrop = item.str("backdrop_url").ifBlank { info.url }
    val title = item.obj("series_preview")?.str("title").orEmpty().ifBlank { info.title }
    val episode = item.str("kind") == "episode"
    val season = item.int("season_number")
    val runtime = if ("file_name" in card) card.num("duration") else item.num("duration_seconds")
    val metadata = listOf(
        if (episode && season != null) stringResource(
            R.string.card_season_episode, season, item.str("episode_number")
        ) else item.str("year"),
        runtimeLabel(runtime),
        if (episode && title != item.str("title")) item.str("title")
        else item.primaryGenre(),
        item.str("age_rating"),
    ).filter { it.isNotBlank() }.joinToString("   ·   ")
    val compact = height < 150.dp
    Box(Modifier.fillMaxWidth().height(height).background(Night)) {
        if (backdrop.isNotBlank()) {
            Box(Modifier.align(Alignment.CenterEnd).fillMaxHeight().fillMaxWidth(.62f)) {
                key(backdrop) {
                    var loading by remember { mutableStateOf(true) }
                    if (loading) Block(Modifier.fillMaxSize())
                    AsyncImage(
                        api.art(backdrop), null, Modifier.fillMaxSize(),
                        contentScale = ContentScale.Crop,
                        onSuccess = { loading = false },
                        onError = { loading = false },
                    )
                }
                Spacer(Modifier.matchParentSize().background(Brush.horizontalGradient(
                    0f to Night, .31f to Night.copy(alpha = .85f), .78f to Color.Transparent
                )).background(Brush.verticalGradient(0f to Color.Transparent, .7f to Color.Transparent, 1f to Night)))
            }
        }
        Column(
            Modifier.align(Alignment.TopStart)
                .fillMaxWidth(if (LocalLibraryTabs.current) LibraryContentFraction else .61f)
                .padding(start = 34.dp, top = 6.dp),
            verticalArrangement = Arrangement.spacedBy(if (compact) 3.dp else 6.dp),
        ) {
            Text(title, fontSize = if (compact) 21.sp else 26.sp, lineHeight = if (compact) 24.sp else 30.sp, fontWeight = FontWeight.Bold,
                maxLines = 1, overflow = TextOverflow.Ellipsis, color = Color.White)
            if (metadata.isNotBlank()) Text(metadata, fontSize = 13.sp, lineHeight = 17.sp,
                color = Color(0xffcbd5e1), maxLines = 1, overflow = TextOverflow.Ellipsis)
            val summary = item.str("overview").ifBlank { item.str("tagline") }
            if (summary.isNotBlank()) {
                PreviewSummary(summary, compact, focus, Modifier.weight(1f)) { focus?.openCard(card) }
            }
        }
    }
}

@Composable
private fun PreviewSummary(
    summary: String,
    compact: Boolean,
    focus: PreviewFocus?,
    modifier: Modifier,
    open: () -> Unit,
) {
    val style = LocalTextStyle.current.copy(
        fontSize = if (compact) 13.sp else 14.sp,
        lineHeight = if (compact) 16.sp else 18.sp,
        color = Color(0xffe2e8f0),
    )
    val measurer = rememberTextMeasurer()
    BoxWithConstraints(modifier.fillMaxWidth()) {
        // Measure before reserving space for the link so it cannot cause its own overflow.
        val truncated = measurer.measure(
            summary, style, maxLines = 6, constraints = constraints.copy(minHeight = 0),
        ).hasVisualOverflow
        Column {
            Text(summary, Modifier.weight(1f, fill = false), style = style,
                maxLines = 6, overflow = TextOverflow.Ellipsis)
            if (truncated && focus != null) {
                var focused by remember { mutableStateOf(false) }
                Text(
                    tr(R.string.more_text),
                    Modifier.focusProperties { down = focus.returnTo }
                        .onFocusChanged { focused = it.isFocused }
                        .background(if (focused) Blue else Color.Transparent, Corners)
                        .clickable(onClick = open)
                        .padding(horizontal = 6.dp, vertical = 3.dp),
                    color = if (focused) Color.White else Highlight,
                    textDecoration = TextDecoration.Underline,
                    fontSize = 13.sp, lineHeight = 17.sp, maxLines = 1,
                )
            }
        }
    }
}
