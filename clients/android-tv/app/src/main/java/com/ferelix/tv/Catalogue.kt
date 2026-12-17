package com.ferelix.tv

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.lifecycle.viewmodel.compose.viewModel
import coil3.compose.AsyncImage
import java.net.URLEncoder
import kotlinx.coroutines.*

private val Obj.title
    get() = str("title").ifBlank { str("file_name") }
private val Obj.identity
    get() = str("kind") + str("id")
private val Obj.poster
    get() = str("poster_url").ifBlank { str("thumbnail_url") }

@Composable
fun Poster(api: Api, item: Obj, modifier: Modifier = Modifier, open: (Obj) -> Unit) {
    var focus by remember { mutableStateOf(false) }
    val episode = item.str("kind") == "episode"
    Column(
        modifier
            .onFocusChanged { focus = it.isFocused }
            .scale(if (focus) 1.035f else 1f)
            .clip(Corners)
            .border(2.dp, if (focus) Highlight else Color.Transparent, Corners)
            .clickable(interactionSource = null, indication = null) { open(item) }
            .padding(3.dp)
    ) {
        Box(
            Modifier.fillMaxWidth()
                .aspectRatio(if (episode) 1.65f else .68f)
                .clip(Corners)
                .background(Panel)
        ) {
            Text(item.title, Modifier.padding(10.dp), fontSize = 14.sp, maxLines = 4, color = Muted)
            AsyncImage(
                api.image(item.poster),
                null,
                Modifier.fillMaxSize(),
                contentScale = ContentScale.Crop,
            )
            if (item.str("watched") == "true")
                Text(
                    "✓",
                    Modifier.align(Alignment.TopEnd).background(Blue).padding(horizontal = 6.dp),
                )
            if (item.str("availability") == "missing")
                Text(tr(R.string.unavailable), Modifier.align(Alignment.Center).background(Night))
            if (item.num("progress_percent") > 0)
                Box(
                    Modifier.align(Alignment.BottomStart)
                        .fillMaxWidth(
                            (item.num("progress_percent") / 100).toFloat().coerceIn(0f, 1f)
                        )
                        .height(4.dp)
                        .background(Blue)
                )
        }
        val prefix = item.int("episode_number")?.let { "E$it · " }.orEmpty()
        Text(
            prefix + item.title,
            Modifier.padding(4.dp),
            fontSize = 13.sp,
            lineHeight = 16.sp,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            color = if (focus) Highlight else Color.White,
        )
    }
}

@Composable
private fun Shelf(
    api: Api,
    title: String,
    items: List<Obj>,
    focusFirst: Boolean = false,
    restore: Boolean = true,
    open: (Obj) -> Unit,
) {
    Text(title, Modifier.padding(start = 34.dp), fontWeight = FontWeight.Bold, fontSize = 18.sp)
    var selected by rememberSaveable { mutableStateOf("") }
    LazyRow(
        Modifier.fillMaxWidth().focusRestorer().focusGroup(),
        horizontalArrangement = Arrangement.spacedBy(9.dp),
        contentPadding = PaddingValues(horizontal = 32.dp, vertical = 10.dp),
    ) {
        items(items, key = { it.identity }) { card ->
            var mod = Modifier.width(if (card.str("kind") == "episode") 207.dp else 125.dp)
            if (
                restore &&
                    (selected == card.identity ||
                        ((focusFirst || selected.isNotEmpty()) &&
                            card == items.first() &&
                            items.none { it.identity == selected }))
            )
                mod = mod.initialFocus()
            Poster(api, card, mod) {
                selected = it.identity
                open(it)
            }
        }
    }
}

@Composable
fun Home(api: Api, go: (String) -> Unit, open: (Obj) -> Unit) {
    val model: HomeModel = viewModel()
    val (libraries, shelves, error, loaded) = model.state.collectAsState().value
    var retry by remember { mutableIntStateOf(0) }
    var last by rememberSaveable { mutableStateOf("home") }
    val state = rememberLazyListState()
    LaunchedEffect(retry) {
        model.refresh(api)
        if (last.startsWith("row:") || last in setOf("resume", "next", "recent")) {
            if (model.state.value.shelves.none { it.key == last }) last = "home"
        }
    }
    Column(Modifier.fillMaxSize()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 32.dp, vertical = 14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Logo()
            LazyRow(
                Modifier.weight(1f).focusGroup(),
                horizontalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                item {
                    Action(
                        tr(R.string.home),
                        if (last == "home") Modifier.initialFocus() else Modifier,
                        primary = true,
                    ) {
                        last = "home"
                        retry++
                    }
                }
                items(libraries) { lib ->
                    val route =
                        "library/${lib.int("id")}/${if(lib.str("library_type")=="movie")"movie" else "series"}"
                    Action(
                        lib.str("name"),
                        if (last == route) Modifier.initialFocus() else Modifier,
                    ) {
                        last = route
                        go(route)
                    }
                }
            }
            Action(
                tr(R.string.search),
                if (last == "search") Modifier.initialFocus() else Modifier,
                icon = Glyph.Search,
                iconOnly = true,
            ) {
                last = "search"
                go(last)
            }
            Action(
                tr(R.string.settings),
                if (last == "settings") Modifier.initialFocus() else Modifier,
                icon = Glyph.Settings,
                iconOnly = true,
            ) {
                last = "settings"
                go(last)
            }
        }
        when {
            error -> Failure { retry++ }
            !loaded -> Busy()
            shelves.isEmpty() -> Text(tr(R.string.empty), Modifier.padding(36.dp), color = Muted)
            else ->
                LazyColumn(
                    Modifier.fillMaxSize(),
                    state = state,
                    contentPadding = PaddingValues(bottom = 32.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(shelves, key = { it.key }) { row ->
                        Shelf(api, row.name, row.cards, restore = last == row.key) {
                            last = row.key
                            open(it)
                        }
                    }
                }
        }
    }
}

@Composable
fun Grid(api: Api, library: String?, kind: String?, open: (Obj) -> Unit) {
    var query by rememberSaveable { mutableStateOf("") }
    var sort by rememberSaveable { mutableIntStateOf(0) }
    var unwatched by rememberSaveable { mutableStateOf(false) }
    var data by remember { mutableStateOf(listOf<Obj>()) }
    var limit by rememberSaveable { mutableIntStateOf(48) }
    var error by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    var selected by rememberSaveable { mutableStateOf("") }
    val state = rememberLazyGridState()
    val filters = "$query/$sort/$unwatched"
    val order = listOf("title", "added", "release")
    val names = listOf(R.string.title, R.string.added, R.string.release)
    LaunchedEffect(filters, limit, retry) {
        error = false
        loading = true
        try {
            val params =
                if (library != null)
                    "library_id=$library&kind=$kind&sort=${order[sort]}" +
                        if (unwatched) "&watched=false" else ""
                else "q=" + URLEncoder.encode(query, "UTF-8")
            if (library == null) delay(300)
            if (library == null && query.isBlank()) data = emptyList()
            else
                while (data.size < limit) {
                    val page = api.rows("items?$params&skip=${data.size}&limit=48")
                    val previous = data.size
                    data = (data + page).distinctBy { it.identity }
                    if (data.size == previous) break
                    if (page.size < 48) break
                }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = true
        } finally {
            loading = false
        }
    }
    fun reset() {
        selected = ""
        data = emptyList()
        limit = 48
    }
    Column(Modifier.fillMaxSize().padding(horizontal = 32.dp)) {
        Row(
            Modifier.padding(vertical = 15.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Logo()
            val initial = if (selected.isBlank()) Modifier.initialFocus() else Modifier
            if (library == null)
                OutlinedTextField(
                    query,
                    {
                        query = it.take(200)
                        reset()
                    },
                    initial.weight(1f).remoteInput(),
                    singleLine = true,
                    placeholder = { Text(tr(R.string.search)) },
                )
            else {
                Action(tr(R.string.sort) + " · " + tr(names[sort]), initial) {
                    sort = (sort + 1) % 3
                    reset()
                }
                Action(tr(if (unwatched) R.string.unwatched else R.string.all)) {
                    unwatched = !unwatched
                    reset()
                }
            }
        }
        if (error) Failure { retry++ }
        else if (data.isEmpty() && !loading) Text(tr(R.string.empty), color = Muted)
        else
            LazyVerticalGrid(
                GridCells.Fixed(6),
                state = state,
                verticalArrangement = Arrangement.spacedBy(12.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                contentPadding = PaddingValues(vertical = 10.dp),
            ) {
                itemsIndexed(data, key = { _, it -> it.identity }) { index, card ->
                    if (index >= data.size - 8 && data.size == limit)
                        LaunchedEffect(limit) { limit += 48 }
                    Poster(
                        api,
                        card,
                        if (card.identity == selected) Modifier.initialFocus() else Modifier,
                    ) {
                        selected = it.identity
                        open(it)
                    }
                }
            }
    }
}

@Composable
fun Detail(
    api: Api,
    id: Int,
    isFile: Boolean,
    open: (Obj) -> Unit,
    play: (Int, Int, Long, Int, Int) -> Unit,
) {
    var item by remember { mutableStateOf<Obj?>(null) }
    var file by remember { mutableStateOf<Obj?>(null) }
    var children by remember { mutableStateOf(listOf<Obj>()) }
    var continuation by remember { mutableStateOf<Obj?>(null) }
    var error by remember { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    var audio by rememberSaveable { mutableIntStateOf(-2) }
    var sub by rememberSaveable { mutableIntStateOf(-2) }
    var pages by rememberSaveable { mutableIntStateOf(1) }
    var childSelected by rememberSaveable { mutableStateOf(false) }
    val state = rememberLazyListState()
    LaunchedEffect(retry, pages) {
        error = false
        try {
            val detail = item ?: api.get(if (isFile) "media/$id" else "items/$id")
            val type = detail.str("kind")
            val path =
                when (type) {
                    "season" -> "parent_id=$id&kind=episode"
                    "series" -> "parent_id=$id"
                    "collection" -> "collection_id=$id"
                    else -> null
                }
            if (path != null) {
                while (children.size < pages * 48) {
                    val more = api.rows("items?$path&skip=${children.size}&limit=48")
                    children = children + more
                    if (more.size < 48) break
                }
                if (type == "series" || type == "season")
                    continuation = api.get("items/$id/continuation")
            }
            file =
                if (isFile) detail
                else
                    (continuation?.int("media_file_id") ?: detail.int("playable_file_id"))?.let {
                        api.get("media/$it")
                    }
            item = detail
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = true
        }
    }
    if (error) {
        Failure { retry++ }
        return
    }
    val d = item ?: return Busy()
    val f = file
    val viewing = if (isFile) d.obj("user_view") else d
    val resumeAt =
        continuation?.num("position_seconds")
            ?: viewing?.takeIf { it.str("resume_active") == "true" }?.num("position_seconds")
            ?: 0.0
    val pos = (resumeAt * 1000).toLong()
    Box(Modifier.fillMaxSize()) {
        AsyncImage(
            api.image(d.str("backdrop_url")),
            null,
            Modifier.fillMaxSize().alpha(.38f),
            contentScale = ContentScale.Crop,
        )
        Box(
            Modifier.fillMaxSize()
                .background(
                    Brush.horizontalGradient(
                        listOf(Night, Night.copy(alpha = .65f), Color.Transparent)
                    )
                )
        )
        LazyColumn(
            Modifier.fillMaxSize(),
            state = state,
            contentPadding = PaddingValues(vertical = 28.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Row(
                    Modifier.padding(horizontal = 34.dp, vertical = 20.dp),
                    horizontalArrangement = Arrangement.spacedBy(24.dp),
                ) {
                    if (d.poster.isNotEmpty())
                        AsyncImage(
                            api.image(d.poster),
                            null,
                            Modifier.width(164.dp).height(246.dp).clip(Corners),
                            contentScale = ContentScale.Crop,
                        )
                    Column(
                        Modifier.widthIn(max = 640.dp),
                        verticalArrangement = Arrangement.spacedBy(9.dp),
                    ) {
                        Text(d.title, fontSize = 28.sp, fontWeight = FontWeight.Bold, maxLines = 2)
                        val v = f?.track("video")
                        Text(
                            listOfNotNull(
                                    d.int("year")?.toString(),
                                    f?.num("duration")?.let { "${(it/60).toInt()} min" },
                                    v?.int("height")?.let { "${it}p" },
                                    v?.str("codec")?.uppercase(),
                                    d.list("genres").take(3).joinToString(", ") { it.str("name") },
                                )
                                .filter { it.isNotBlank() }
                                .joinToString("   ·   "),
                            color = Muted,
                            fontSize = 14.sp,
                        )
                        if (d.str("overview").isNotBlank())
                            Text(
                                d.str("overview"),
                                maxLines = 4,
                                overflow = TextOverflow.Ellipsis,
                                fontSize = 15.sp,
                                lineHeight = 20.sp,
                            )
                        val credits =
                            d.list("credits").take(4).joinToString(" · ") { it.str("name") }
                        if (credits.isNotBlank())
                            Text(credits, color = Muted, maxLines = 1, fontSize = 13.sp)
                        if (f != null) {
                            val target = continuation?.obj("item")
                            if (target != null) Text(target.title, maxLines = 1)
                            fun start(at: Long) {
                                childSelected = false
                                play(
                                    if (isFile) 0 else target?.int("id") ?: id,
                                    f.int("id")!!,
                                    at,
                                    audio,
                                    sub,
                                )
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                Action(
                                    tr(if (pos > 0) R.string.continue_play else R.string.play),
                                    if (childSelected) Modifier else Modifier.initialFocus(),
                                    true,
                                    icon = Glyph.Play,
                                ) {
                                    start(pos)
                                }
                                if (pos > 0)
                                    Action(tr(R.string.restart), icon = Glyph.Restart) { start(0) }
                            }
                            TrackButtons(f, audio, sub, { audio = it }, { sub = it })
                        } else if (children.isEmpty()) Text(tr(R.string.unavailable))
                    }
                }
            }
            if (children.isNotEmpty())
                item {
                    val name =
                        tr(
                            if (children.first().str("kind") == "season") R.string.season
                            else R.string.episode
                        )
                    Shelf(api, name, children, f == null, childSelected || f == null) {
                        childSelected = true
                        open(it)
                    }
                }
            if (children.size == pages * 48)
                item { Action(tr(R.string.more), Modifier.padding(start = 32.dp)) { pages++ } }
        }
    }
}

@Composable
fun TrackButtons(
    file: Obj,
    audio: Int,
    sub: Int,
    pickAudio: (Int) -> Unit,
    pickSub: (Int) -> Unit,
    compact: Boolean = false,
    onMenuHeight: (Int) -> Unit = {},
) {
    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
        for (kind in listOf("audio", "subtitle")) {
            val tracks = file.list("${kind}_tracks")
            if (tracks.isEmpty()) continue
            val isAudio = kind == "audio"
            val ids = tracks.map { it.index to it.label() }
            val choices = if (isAudio) ids else listOf(-1 to tr(R.string.off)) + ids
            val selected =
                when (val value = if (isAudio) audio else sub) {
                    -2 -> file.int("default_${kind}_stream_index") ?: choices.first().first
                    else -> value
                }
            val label =
                if (compact)
                    tr(if (isAudio) R.string.audio else R.string.subtitles) + "  (${ids.size})"
                else choices.firstOrNull { it.first == selected }?.second ?: tr(R.string.off)
            ChoiceMenu(
                label,
                if (isAudio) Glyph.Audio else Glyph.Captions,
                choices,
                selected,
                Modifier.widthIn(max = if (compact) 150.dp else 235.dp),
                onMenuHeight,
                flags = remember(tracks) { tracks.associate { it.index to it.flagRegion() } },
                choose = if (isAudio) pickAudio else pickSub,
            )
        }
    }
}
