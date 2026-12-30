package app.ferelix

import androidx.activity.compose.BackHandler
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import kotlin.random.Random
import kotlinx.coroutines.*

internal data class Letter(val label: String, val offset: Int, val count: Int)

internal fun alphabet(counts: Obj, descending: Boolean): List<Letter> {
    val letters = "#ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    var offset = 0
    return (if (descending) letters.reversed() else letters).map {
        val label = it.toString()
        val count = counts.int(label) ?: 0
        Letter(label, offset, count).also { offset += count }
    }
}

internal fun libraryScope(library: String, kind: String, filter: Int): String {
    val scope = "library_id=$library&kind=$kind"
    if (kind == "collection") return scope
    return scope +
        "&available_titles=true" +
        when (filter) {
            1 -> "&watched=false"
            2 -> "&watched=true"
            3 -> "&preset=duplicates"
            4 -> "&preset=unmatched"
            else -> ""
        }
}

// TV tabs share the top of the preview or filter row without covering their text.
internal const val LibraryContentFraction = .55f
internal val LocalLibraryTabs = staticCompositionLocalOf { false }

@Composable
fun Library(
    api: Api,
    id: String,
    kind: String,
    open: (Obj) -> Unit,
    row: Obj? = null,
    header: SectionHeader,
) {
    val prefs = remember(api) { api.context.getSharedPreferences("library-tabs", 0) }
    val pref = "${api.sessionId}:$id"
    val tabs = listOf(R.string.recommended, R.string.library, R.string.collections)
    var tab by
        rememberSaveable(id) {
            mutableIntStateOf(if (row != null) 1 else prefs.getInt(pref, 0).coerceIn(tabs.indices))
        }
    val controls = remember { FocusRequester() }
    val activeTab = remember { FocusRequester() }
    var inGrid by remember { mutableStateOf(false) }
    BackHandler(inGrid && !mobile()) { activeTab.requestFocus() }
    Column(Modifier.fillMaxSize()) {
        val sections: @Composable () -> Unit = {
            Row(
                Modifier.focusGroup().then(
                    if (mobile()) Modifier.touchScroll()
                    else Modifier.horizontalScroll(rememberScrollState())
                ),
                horizontalArrangement = Arrangement.spacedBy(22.dp),
            ) {
                tabs.forEachIndexed { index, label ->
                    val active = index == tab
                    val mod =
                        if (active) Modifier.focusRequester(activeTab).initialFocus() else Modifier
                    LibraryTab(
                        tr(label),
                        active,
                        mod.focusProperties { if (tab != 0) down = controls },
                    ) {
                        tab = index
                        prefs.edit().putInt(pref, index).apply()
                    }
                }
            }
        }
        if (mobile()) {
            header(null)
            Box(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
                contentAlignment = Alignment.Center) { sections() }
        }
        Box(Modifier.fillMaxSize()) {
            key(id, tab) {
                if (tab == 0) {
                    CompositionLocalProvider(LocalLibraryTabs provides !mobile()) {
                        Recommendations(api, id, open)
                    }
                } else {
                    Column(Modifier.fillMaxSize().onFocusChanged { inGrid = it.hasFocus }.focusGroup()) {
                        LibraryGrid(
                            api, id, if (tab == 2) "collection" else kind, controls, activeTab,
                            if (tab == 1) row else null, open,
                        )
                    }
                }
            }
            if (!mobile()) {
                Box(
                    Modifier.align(Alignment.TopEnd).fillMaxWidth(1f - LibraryContentFraction)
                        .padding(top = 10.dp, end = 20.dp).wrapContentWidth(Alignment.End)
                        .background(Night.copy(alpha = .84f), Corners)
                        .padding(horizontal = 12.dp)
                ) { sections() }
            }
        }
    }
}

@Composable
internal fun LibraryTab(
    label: String,
    active: Boolean,
    modifier: Modifier = Modifier,
    select: () -> Unit,
) {
    var focused by remember { mutableStateOf(false) }
    Column(
        modifier
            .width(IntrinsicSize.Max)
            .onFocusChanged { focused = it.isFocused }
            .semantics { selected = active }
            .clickable(
                interactionSource = null,
                indication = null,
                role = Role.Tab,
                onClick = select,
            )
    ) {
        Text(
            label,
            Modifier.padding(vertical = 7.dp),
            fontWeight = FontWeight.SemiBold,
            fontSize = 16.sp,
            lineHeight = 22.sp,
            color =
                when {
                    focused -> Highlight
                    active -> Color.White
                    else -> Muted
                },
        )
        Spacer(
            Modifier.fillMaxWidth().height(2.dp).background(if (active) Blue else Color.Transparent)
        )
    }
}

// One bounded, in-memory preview per signed-in Api. A fresh request always follows.
internal class LibrarySnapshot(
    private val id: String,
    private val revision: Int,
    private val locale: String,
    private val seed: Int,
    private val timestamp: Long,
    private val shelves: List<ShelfData>,
) {
    fun restore(library: String, version: Int, language: String, shuffle: Int, now: Long): List<ShelfData>? {
        if (library != id || version != revision || language != locale ||
            now - timestamp !in 0L until 30 * 60_000L) return null
        if (seed != shuffle && shelves.any { !it.browse?.str("seed").isNullOrBlank() }) return null
        return shelves
    }
}

@Composable
private fun Recommendations(api: Api, id: String, open: (Obj) -> Unit) {
    val seed = rememberSaveable(id) { Random.nextInt(Int.MAX_VALUE) }
    val revision = api.catalogueRevision
    val locale = api.language
    var rows by remember(api, id, locale) {
        mutableStateOf(api.lastRecommendations?.restore(id, revision, locale, seed, android.os.SystemClock.elapsedRealtime()))
    }
    var error by remember { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    var last by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(api, id, locale, retry, revision) {
        error = false
        try {
            val result = api.rows("libraries/$id/rows?seed=$seed")
            val fresh = withContext(Dispatchers.Default) {
                result.map { it.shelf(api, inLibrary = true) }.filter { it.cards.isNotEmpty() }
            }
            rows = fresh
            api.lastRecommendations =
                if (fresh.isNotEmpty() && fresh.sumOf { it.cards.size } <= 300)
                    LibrarySnapshot(id, revision, locale, seed, android.os.SystemClock.elapsedRealtime(), fresh)
                else null
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            error = true
        }
    }
    val list = androidx.compose.foundation.lazy.rememberLazyListState()
    val shelves = rows
    when {
        error -> Failure { retry++ }
        shelves == null -> CatalogueSkeleton(recommendedPadding)
        shelves.isEmpty() -> Text(tr(R.string.empty), Modifier.padding(32.dp), color = Muted)
        else ->
            CatalogueShelves(api, shelves, list, recommendedPadding) { row, preview ->
                Shelf(
                    api,
                    row.name,
                    row.cards,
                    restore = last == row.key,
                    browse = row.browse,
                    preview = preview,
                ) {
                    last = row.key
                    open(it)
                }
            }
    }
}

@Composable
private fun LibraryGrid(
    api: Api,
    id: String,
    kind: String,
    controls: FocusRequester,
    activeTab: FocusRequester,
    row: Obj?,
    open: (Obj) -> Unit,
) {
    val collections = kind == "collection"
    val sorts = buildList {
        add("title" to tr(R.string.title))
        add("title_desc" to tr(R.string.title_desc))
        add("added" to tr(R.string.added))
        if (collections) {
            add("count" to tr(R.string.item_count))
            add("latest_release" to tr(R.string.latest_release))
            add("latest_added" to tr(R.string.latest_added))
            add("progress" to tr(R.string.progress_sort))
        } else {
            add("release" to tr(R.string.release))
            add("duration" to tr(R.string.duration))
            add("score" to tr(R.string.score))
            add("bitrate" to tr(R.string.bitrate_sort))
            add("resolution" to tr(R.string.resolution_sort))
            if (row != null && row.obj("browse") == null) add("row" to tr(R.string.row_order))
        }
        add("random" to tr(R.string.random_sort))
    }
    val prefs = remember(api) { api.context.getSharedPreferences("library-sort", 0) }
    val keyName = "${api.sessionId}:$id:$kind"
    val rowSort = row?.obj("browse")?.str("sort") ?: "row"
    var sort by rememberSaveable {
        mutableIntStateOf(
            if (row == null)
                sorts
                    .indexOfFirst { it.first == prefs.getString(keyName, "title") }
                    .coerceAtLeast(0)
            else sorts.indexOfFirst { it.first == rowSort.removeSuffix("_asc") }.coerceAtLeast(0)
        )
    }
    var reverse by rememberSaveable {
        mutableStateOf(
            if (row == null) prefs.getBoolean("$keyName:reverse", false)
            else rowSort.endsWith("_asc")
        )
    }
    var seed by rememberSaveable {
        mutableLongStateOf(row?.str("seed")?.toLongOrNull() ?: Random.nextLong(4294967296L))
    }
    val order = sorts[sort].first
    val sortKey =
        if (reverse && order == "row") "row_reverse"
        else if (reverse && order !in listOf("title", "title_desc", "random")) order + "_asc"
        else order
    var filter by rememberSaveable { mutableIntStateOf(0) }
    var field by rememberSaveable { mutableStateOf("") }
    var value by rememberSaveable { mutableStateOf("") }
    var choosing by remember { mutableIntStateOf(-1) }
    var rowActive by rememberSaveable { mutableStateOf(row != null) }
    val params =
        if (rowActive && row != null) "library_id=$id&kind=$kind" + row.rowCriteria()
        else
            libraryScope(id, kind, filter) +
                when (field) {
                    "advanced" -> "&advanced=" + encode(value)
                    else -> facetQuery(field, value)
                }
    var counts by remember(params) { mutableStateOf<Obj?>(null) }
    LaunchedEffect(params, api.catalogueRevision) {
        try {
            counts = api.get("items/alphabet?$params")
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            /* Sequential browsing still works without an index. */
        }
    }
    val letters =
        remember(counts, sort) {
            counts?.let { alphabet(it, sorts[sort].first == "title_desc") }.orEmpty()
        }
    val total = remember(letters) { letters.takeIf { it.isNotEmpty() }?.sumOf { it.count } }
    val control = Modifier.focusProperties { up = activeTab }
        .then(if (mobile()) Modifier else Modifier.widthIn(max = 162.dp))
    Row(
        if (mobile()) Modifier.padding(horizontal = 12.dp, vertical = 6.dp).touchScroll()
        else Modifier.fillMaxWidth(LibraryContentFraction).height(58.dp)
            .padding(start = 32.dp, end = 8.dp).horizontalScroll(rememberScrollState()),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (!collections) {
            val filters =
                listOf(
                    tr(R.string.all),
                    tr(R.string.unwatched),
                    tr(R.string.watched),
                    tr(R.string.duplicates),
                    tr(R.string.unmatched),
                    tr(R.string.genre),
                    tr(R.string.year),
                    tr(R.string.decade),
                    tr(R.string.film_director),
                    tr(R.string.actor),
                    tr(R.string.track_technology),
                    tr(R.string.advanced),
                )
            val fields =
                listOf("genre", "year", "decade", "director", "actor", "technology", "advanced")
            if (choosing >= 5) {
                val picked = fields[choosing - 5]
                val submit: (String) -> Unit = {
                    rowActive = false
                    if (order == "row") sort = 0
                    filter = choosing
                    field = picked
                    value = it
                    choosing = -1
                }
                if (picked == "advanced")
                    AdvancedFilters(
                        if (field == "advanced") value else "",
                        { choosing = -1 },
                        submit,
                    )
                else
                    FacetPicker(api, id, kind, picked, filters[choosing], { choosing = -1 }, submit)
            }
            ChoiceMenu(
                if (rowActive && row != null) row.str("title").take(26)
                else if (filter in 5 until filters.lastIndex) value else filters[filter],
                null,
                filters.mapIndexed { i, s -> i to s },
                filter,
                modifier = control.focusRequester(controls),
                field = true,
                menuWidth = 180.dp,
            ) {
                if (it < 5) {
                    rowActive = false
                    if (order == "row") sort = 0
                    filter = it
                    field = ""
                    value = ""
                } else choosing = it
            }
        }
        Text(tr(R.string.sort), color = Muted, fontSize = 13.sp)
        ChoiceMenu(
            sorts[sort].second +
                (if (order == "random" || order.startsWith("title")) ""
                else if (reverse) " ↑" else " ↓"),
            null,
            sorts.mapIndexedNotNull { i, s ->
                if (!rowActive && s.first == "row") null else i to s.second
            },
            sort,
            modifier = if (collections) control.focusRequester(controls) else control,
            field = true,
            menuWidth = 220.dp,
            allowReselect = true,
        ) {
            reverse =
                it == sort &&
                    !reverse &&
                    sorts[it].first !in listOf("title", "title_desc", "random")
            sort =
                when {
                    it == sort && order == "title" ->
                        sorts.indexOfFirst { it.first == "title_desc" }
                    it == sort && order == "title_desc" ->
                        sorts.indexOfFirst { it.first == "title" }
                    else -> it
                }
            if (sorts[it].first == "random") seed = Random.nextLong(4294967296L)
            if (row == null)
                prefs
                    .edit()
                    .putString(keyName, sorts[sort].first)
                    .putBoolean("$keyName:reverse", reverse)
                    .apply()
        }
        if (total != null) {
            val label = if (collections) R.plurals.collection_count else R.plurals.title_count
            Text(
                pluralStringResource(label, total, total),
                Modifier.background(Color.White.copy(.1f), Corners)
                    .padding(horizontal = 7.dp, vertical = 3.dp),
                fontSize = 11.sp,
                lineHeight = 15.sp,
                color = Color(0xffd1d5db),
                fontWeight = FontWeight.Medium,
            )
        }
    }
    Box(Modifier.fillMaxSize()) {
        key(sortKey, params, seed) {
            PagedLibrary(api, params + "&seed=$seed", sortKey, letters, total, open)
        }
    }
}

private const val PAGE = 48

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun PagedLibrary(
    api: Api,
    params: String,
    sort: String,
    letters: List<Letter>,
    indexedTotal: Int?,
    open: (Obj) -> Unit,
) {
    val cache = remember {
        androidx.compose.foundation.lazy.layout.LazyLayoutCacheWindow(
            ahead = 320.dp,
            behind = 240.dp,
        )
    }
    val state = rememberLazyGridState(cacheWindow = cache)
    val pages = remember(api.catalogueRevision) { mutableStateMapOf<Int, List<GridEntry>>() }
    GridArtwork(api, state, pages, PAGE)
    val repeats = remember(state) { GridRepeats() }
    var end by remember(api.catalogueRevision) { mutableStateOf<Int?>(null) }
    var selected by rememberSaveable { mutableIntStateOf(-1) }
    var jump by remember { mutableIntStateOf(-1) }
    var focusedIndex by remember { mutableIntStateOf(-1) }
    val rail = remember { List(27) { FocusRequester() } }
    var failed by remember { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    var destination by remember { mutableIntStateOf(-1) }
    val targetIndex = destination
    val transition = remember(targetIndex) { Animatable(0f) }
    LaunchedEffect(targetIndex) {
        if (targetIndex < 0) return@LaunchedEffect
        try {
            val delta = targetIndex - state.firstVisibleItemIndex
            if (kotlin.math.abs(delta) <= 12) {
                state.animateScrollToItem(targetIndex)
            } else {
                // Fade through a short slide instead of requesting every intervening page.
                val direction = if (delta > 0) 1f else -1f
                transition.animateTo(-direction, tween(90))
                state.scrollToItem(targetIndex)
                transition.snapTo(direction)
                transition.animateTo(0f, tween(160))
            }
            jump = targetIndex
        } finally {
            if (destination == targetIndex) destination = -1
        }
    }
    val alphabetical = sort == "title" || sort == "title_desc"
    val page by remember(state) { derivedStateOf { state.firstVisibleItemIndex / PAGE } }
    val currentLetter by
        remember(state, letters) {
            derivedStateOf {
                val index = if (focusedIndex >= 0) focusedIndex else state.firstVisibleItemIndex
                letters.indexOfFirst { index in it.offset until it.offset + it.count }
            }
        }
    val total = end ?: indexedTotal
    // Load only the viewport and its neighbours, including after a jump to a distant letter.
    LaunchedEffect(page, retry, api.catalogueRevision) {
        failed = false
        try {
            for (p in listOf(page, page + 1, page - 1)) {
                if (p < 0 || p in pages || p * PAGE >= (end ?: indexedTotal ?: Int.MAX_VALUE))
                    continue
                val result = api.rows("items?$params&sort=$sort&skip=${p*PAGE}&limit=$PAGE")
                pages[p] = withContext(Dispatchers.Default) { result.map(::GridEntry) }
                if (result.size < PAGE) end = p * PAGE + result.size
            }
            pages.keys
                .toList()
                .filter { kotlin.math.abs(it - page) > 2 }
                .forEach { pages.remove(it) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
        }
    }
    val phone = phonePosters()
    val columns = gridColumns()
    when {
        failed -> Failure { retry++ }
        total == 0 -> Text(tr(R.string.empty), Modifier.padding(32.dp), color = Muted)
        else ->
            Row(
                Modifier.fillMaxSize()
                    .padding(
                        start = phone?.start(alphabetical) ?: LibraryGridMetrics.start(mobile()),
                        end = phone?.end(alphabetical) ?: LibraryGridMetrics.end,
                        bottom = 12.dp,
                    )
            ) {
                LazyVerticalGrid(
                    GridCells.Fixed(columns),
                    Modifier.weight(1f)
                        .fillMaxHeight()
                        .revealTopOnFocus(state)
                        .onPreviewKeyEvent {
                            val key = it.nativeKeyEvent
                            key.action == android.view.KeyEvent.ACTION_DOWN &&
                                (key.keyCode == android.view.KeyEvent.KEYCODE_DPAD_DOWN ||
                                    key.keyCode == android.view.KeyEvent.KEYCODE_DPAD_UP) &&
                                repeats.consume(key.keyCode, key.repeatCount, key.eventTime)
                        }
                        .graphicsLayer {
                            translationY = size.height * .09f * transition.value
                            alpha = 1f - kotlin.math.abs(transition.value)
                        },
                    state = state,
                    horizontalArrangement = Arrangement.spacedBy(if (phone != null) PhonePosters.gap else LibraryGridMetrics.gap),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                    contentPadding = PaddingValues(vertical = 8.dp),
                ) {
                    items(total ?: ((page + 2) * PAGE)) { index ->
                        val entry = pages[index / PAGE]?.getOrNull(index % PAGE)
                        val card = entry?.item
                        if (card == null) PosterSkeleton()
                        else {
                            val target = index == jump || (jump < 0 && index == selected)
                            val mod = if (target) Modifier.initialFocus() else Modifier
                            Poster(
                                api,
                                card,
                                mod.onFocusChanged {
                                        if (it.isFocused) {
                                            focusedIndex = index
                                            jump = -1
                                            selected = -1
                                        }
                                    }
                                    .focusProperties {
                                        if (
                                            alphabetical &&
                                                (index % columns == columns - 1 ||
                                                    index == total?.minus(1))
                                        ) {
                                            val pos = letters.indexOfFirst {
                                                index in it.offset until it.offset + it.count
                                            }
                                            if (pos >= 0) right = rail[pos]
                                        }
                                    },
                                info = entry.info,
                                gridEntry = entry,
                            ) {
                                selected = index
                                jump = -1
                                open(it)
                            }
                        }
                    }
                }
                if (alphabetical)
                    Column(
                        Modifier.padding(start = if (phone != null) 0.dp else LibraryGridMetrics.indexGap)
                            .width(LibraryGridMetrics.indexWidth)
                            .fillMaxHeight()
                            .focusGroup()
                    ) {
                        for ((position, letter) in letters.withIndex()) {
                            var focused by remember { mutableStateOf(false) }
                            val current = position == currentLetter
                            Box(
                                Modifier.weight(1f)
                                    .fillMaxWidth()
                                    .focusRequester(rail[position])
                                    .onFocusChanged { focused = it.isFocused }
                                    .background(if (focused) Blue else Color.Transparent, Corners)
                                    .clickable(
                                        enabled = letter.count > 0,
                                        interactionSource = null,
                                        indication = null,
                                    ) {
                                        selected = -1
                                        jump = -1
                                        destination = letter.offset
                                    },
                                contentAlignment = Alignment.Center,
                            ) {
                                Text(
                                    letter.label,
                                    fontSize = 11.sp,
                                    lineHeight = 12.sp,
                                    color =
                                        when {
                                            focused -> Color.White
                                            current -> Highlight
                                            letter.count == 0 -> Muted.copy(.3f)
                                            else -> Muted
                                        },
                                )
                            }
                        }
                    }
            }
    }
}
