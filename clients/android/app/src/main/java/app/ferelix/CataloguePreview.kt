package app.ferelix

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.CubicBezierEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.BringIntoViewSpec
import androidx.compose.foundation.gestures.LocalBringIntoViewSpec
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyListState
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.material3.LocalTextStyle
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusProperties
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.layout.layout
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.compose.AsyncImage
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlinx.coroutines.delay

internal val previewPadding = PaddingValues(top = 12.dp, bottom = 32.dp)
internal val previewGap = 5.dp

@Composable
internal fun previewHeight(available: Dp): Dp {
    val artwork = (libraryCardWidth() - 6.dp) / PosterAspect
    // Reserve six synopsis lines without moving the shelf as the selection changes.
    return (available - artwork - 114.dp).coerceIn(118.dp, 200.dp)
}

internal class PreviewFocus(
    val restoreOnEntry: Boolean,
    val weight: () -> Float,
    val activate: (String) -> Unit,
) {
    var returnTo = FocusRequester.Default
    var openCard: (Obj) -> Unit = {}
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
            preview.activate(card?.destination() ?: MORE_CARD)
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
    val active = shelves.indexOfFirst { it.key == selected }.coerceAtLeast(0)
    var routes by rememberSaveable { mutableStateOf(mapOf<String, String>()) }
    val scope = rememberCoroutineScope()
    val requests = remember(api, api.catalogueRevision, api.language) {
        PreviewRequests(scope, api.previewHistory(), api::previewDetails)
    }
    val horizontalScroll = LocalBringIntoViewSpec.current
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val height = previewHeight(maxHeight)
        val density = LocalDensity.current
        val widthPx = constraints.maxWidth
        val heightPx = with(density) { height.roundToPx() }
        val gapPx = with(density) { shelfRowSpacing.spacing.roundToPx() }
        val keys = remember(shelves) { shelves.map { it.key } }
        val position = remember(keys, state) { Animatable(active.toFloat()) }
        val rowSizes = remember(keys, widthPx) { mutableMapOf<Int, Int>() }
        PrefetchPreviews(api, requests, shelves, active, routes, widthPx, heightPx)

        // Scroll one measured shelf while transferring the fixed preview space
        // between siblings. Both movements sample the same interruptible clock.
        LaunchedEffect(position, active) {
            if (shelves.isEmpty()) return@LaunchedEffect
            if (position.value == active.toFloat()) {
                state.requestScrollToItem(active)
                return@LaunchedEffect
            }
            position.animateTo(active.toFloat(), tween(250, easing = ShelfEasing)) {
                val base = value.toInt()
                val pitch = (rowSizes[base] ?: rowSizes[active] ?: 0) + gapPx
                state.requestScrollToItem(base, ((value - base) * pitch).roundToInt())
            }
        }
        CompositionLocalProvider(LocalBringIntoViewSpec provides ShelfScroll) {
            LazyColumn(
                Modifier.fillMaxSize(),
                state = state,
                contentPadding = PaddingValues(top = previewPadding.calculateTopPadding(),
                    bottom = (maxHeight - height).coerceAtLeast(32.dp)),
                verticalArrangement = shelfRowSpacing,
            ) {
                itemsIndexed(shelves, key = { _, row -> row.key }) { index, row ->
                    val focus = remember(position, row.key) {
                        PreviewFocus(active == index, { shelfWeight(position.value, index) }) {
                            routes = routes + (row.key to it)
                            selected = row.key
                        }
                    }
                    val moving by remember(position, index) { derivedStateOf { focus.weight() > 0f } }
                    Column {
                        if (moving || active == index) {
                            PreviewSlot(position, index, focus) {
                                TvCataloguePreview(api, row, focus, routes[row.key], requests, height,
                                    active == index)
                            }
                        }
                        CompositionLocalProvider(LocalBringIntoViewSpec provides horizontalScroll) {
                            Column(Modifier.onSizeChanged { rowSizes[index] = it.height }) {
                                content(row, focus)
                            }
                        }
                    }
                }
            }
        }
    }
}

// Measure at full size once. Only the exposed height and layer placement change
// as the gap opens between the two rows, so the text never wraps mid-transition.
@Composable
private fun PreviewSlot(
    position: Animatable<Float, *>,
    index: Int,
    focus: PreviewFocus,
    content: @Composable () -> Unit,
) {
    Column(Modifier.clipToBounds().layout { measurable, constraints ->
        val panel = measurable.measure(constraints)
        val space = (panel.height * focus.weight()).roundToInt()
        layout(panel.width, space) {
            val y = if (position.value > index) space - panel.height else 0
            panel.placeWithLayer(0, y) {
                alpha = ((focus.weight() - .28f) / .62f).coerceIn(0f, 1f)
            }
        }
    }) {
        content()
        Spacer(Modifier.height(previewGap))
    }
}

private val ShelfEasing = CubicBezierEasing(.42f, 0f, .58f, 1f)

private fun shelfWeight(position: Float, index: Int) =
    (1f - abs(position - index)).coerceIn(0f, 1f)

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
    selected: String?,
    requests: PreviewRequests,
    height: Dp,
    active: Boolean,
) {
    // Keep the previous frame during quick D-pad repeats. Only load a settled selection.
    var route by remember(row.key) { mutableStateOf(selected) }
    LaunchedEffect(selected) {
        val target = selected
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
    var details by remember(requests, card) { mutableStateOf(requests.cached(card)) }
    LaunchedEffect(requests, card, active) {
        if (active && details == null) details = requests.load(card) ?: card
    }
    val item = details
    if (item == null) PreviewSkeleton(height)
    else PreviewPanel(api, card, item, height, focus.takeIf { active && route == selected })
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
                    var loaded by remember { mutableStateOf(false) }
                    val opacity = animateFloatAsState(if (loaded) 1f else 0f,
                        tween(200, delayMillis = 180), label = "previewBackdrop")
                    AsyncImage(
                        api.art(backdrop), null, Modifier.fillMaxSize().graphicsLayer { alpha = opacity.value },
                        contentScale = ContentScale.Crop,
                        onSuccess = { loaded = true },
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
