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
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import androidx.lifecycle.viewmodel.compose.viewModel
import coil3.compose.AsyncImage
import java.net.URLEncoder
import kotlinx.coroutines.*

private val Obj.title
    get() = str("title").ifBlank { str("file_name") }
private val Obj.identity
    get() = str("kind") + str("id").ifBlank { str("tmdb_id") }
private val Obj.poster
    get() = str("poster_url").ifBlank { str("thumbnail_url") }

data class PosterInfo(val title: String, val url: String, val landscape: Boolean)

internal fun Obj.posterInfo(): PosterInfo {
    val episode = str("kind") == "episode"
    val series = if (episode) obj("series_preview") else null
    if (series != null && series.title.isNotBlank())
        return PosterInfo(series.title, series.poster, false)
    return PosterInfo(title, poster, episode)
}

@Composable
private fun BoxScope.PosterProgress(item: Obj) {
    val fraction = (item.num("progress_percent") / 100).toFloat().coerceIn(0f, 1f)
    if (fraction <= 0f) return
    Box(
        Modifier.align(Alignment.BottomStart)
            .fillMaxWidth()
            .height(6.dp)
            .background(Color.Black.copy(alpha = .6f))
    ) {
        Box(
            Modifier.widthIn(min = 2.dp)
                .fillMaxWidth(fraction)
                .fillMaxHeight()
                .background(Color(0xff0055d6))
        )
    }
}

@Composable
fun Poster(
    api: Api,
    item: Obj,
    modifier: Modifier = Modifier,
    info: PosterInfo = item.posterInfo(),
    context: PosterContext = PosterContext.Catalogue,
    open: (Obj) -> Unit,
) {
    var focus by remember { mutableStateOf(false) }
    Column(
        modifier
            .onFocusChanged { focus = it.isFocused }
            .scale(if (focus) 1.035f else 1f)
            .clickable(interactionSource = null, indication = null) { open(item) }
            .padding(3.dp)
    ) {
        Box(
            Modifier.fillMaxWidth()
                .aspectRatio(if (info.landscape) 16f / 9 else 2f / 3)
                .border(2.dp, if (focus) Highlight else Color.Transparent, Corners)
                .clip(Corners)
                .background(Panel)
        ) {
            Text(info.title, Modifier.padding(10.dp), fontSize = 14.sp, maxLines = 4, color = Muted)
            AsyncImage(
                api.image(info.url)
                    ?: item.str("poster").takeIf { it.startsWith("https://image.tmdb.org/t/p/") },
                null,
                Modifier.fillMaxSize(),
                contentScale = ContentScale.Crop,
            )
            val missing = item.str("availability") == "missing"
            if (missing)
                Text(
                    tr(R.string.unavailable).uppercase(),
                    Modifier.align(Alignment.TopCenter)
                        .fillMaxWidth()
                        .background(Color.Black.copy(alpha = .75f))
                        .padding(8.dp),
                    color = Color(0xffffb86a),
                    textAlign = TextAlign.Center,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 12.sp,
                    lineHeight = 16.sp,
                    letterSpacing = .05.em,
                )
            if (item.str("watched") == "true")
                Text(
                    "✓",
                    Modifier.align(Alignment.TopEnd)
                        .padding(top = if (missing) 36.dp else 0.dp)
                        .background(Blue)
                        .padding(horizontal = 6.dp),
                )
            PosterProgress(item)
        }
        Text(
            info.title,
            Modifier.padding(top = 12.dp),
            fontSize = 14.sp,
            lineHeight = 20.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
            overflow = TextOverflow.Ellipsis,
            color = if (focus) Highlight else Color.White,
        )
        PosterDetails(item, context)
    }
}

@Composable
fun Shelf(
    api: Api,
    title: String,
    items: List<Obj>,
    focusFirst: Boolean = false,
    restore: Boolean = true,
    context: PosterContext = PosterContext.Catalogue,
    open: (Obj) -> Unit,
) {
    if (title.isNotEmpty())
        Text(title, Modifier.padding(start = 34.dp), fontWeight = FontWeight.Bold, fontSize = 18.sp)
    var selected by rememberSaveable { mutableStateOf("") }
    LazyRow(
        Modifier.fillMaxWidth().focusRestorer().focusGroup(),
        horizontalArrangement = Arrangement.spacedBy(9.dp),
        contentPadding = PaddingValues(horizontal = 32.dp, vertical = 10.dp),
    ) {
        items(items, key = { it.identity }) { card ->
            val info = card.posterInfo()
            var mod = Modifier.width(if (info.landscape) 207.dp else 175.dp)
            if (
                restore &&
                    (selected == card.identity ||
                        ((focusFirst || selected.isNotEmpty()) &&
                            card == items.first() &&
                            items.none { it.identity == selected }))
            )
                mod = mod.initialFocus()
            Poster(api, card, mod, info, context) {
                selected = it.identity
                open(it)
            }
        }
    }
}

@Composable
fun Home(api: Api, account: AccountMenu, go: (String) -> Unit, open: (Obj) -> Unit) {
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
        CatalogueHeader(libraries, account, "home", last) {
            last = it
            if (it == "home") retry++ else go(it)
        }
        when {
            error -> Failure { retry++ }
            !loaded -> Busy()
            shelves.isEmpty() -> Text(tr(R.string.empty), Modifier.padding(36.dp), color = Muted)
            else ->
                LazyColumn(
                    Modifier.fillMaxSize(),
                    state = state,
                    contentPadding = PaddingValues(top = 22.dp, bottom = 32.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(shelves, key = { it.key }) { row ->
                        Shelf(
                            api, row.name, row.cards, restore = last == row.key,
                            context = if (row.key == "resume") PosterContext.Resume else PosterContext.Catalogue,
                        ) {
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
            val initial = if (selected.isBlank()) Modifier.initialFocus() else Modifier
            if (library == null)
                OutlinedTextField(
                    query,
                    {
                        query = it.take(200)
                        reset()
                    },
                    initial.weight(1f).remoteInput(),
                    shape = Corners,
                    singleLine = true,
                    placeholder = { Text(tr(R.string.search)) },
                )
            else {
                CatalogueButton(tr(R.string.sort) + " · " + tr(names[sort]), initial) {
                    sort = (sort + 1) % 3
                    reset()
                }
                CatalogueButton(tr(if (unwatched) R.string.unwatched else R.string.all)) {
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

// Keep the full heading visible on entry. Scroll only when the focused control needs room.
@OptIn(ExperimentalFoundationApi::class)
private object DetailScroll : androidx.compose.foundation.gestures.BringIntoViewSpec {
    override fun calculateScrollDistance(offset: Float, size: Float, containerSize: Float): Float {
        // Leave space for the focused poster's scale and its last metadata line.
        val bottom = containerSize * .94f
        if (offset >= 0 && offset + size <= bottom) return 0f
        return offset - minOf(containerSize * .32f, (bottom - size).coerceAtLeast(0f))
    }
}

private suspend fun Api.detailRows(filter: String, limit: Int): List<Obj> {
    val result = mutableListOf<Obj>()
    while (result.size < limit) {
        val page = rows("items?$filter&skip=${result.size}&limit=48")
        result += page
        if (page.size < 48) break
    }
    return result
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
fun Detail(
    api: Api,
    id: Int,
    isFile: Boolean,
    open: (Obj) -> Unit,
    back: () -> Unit,
    play: (Int, Int, Long, Int, Int) -> Unit,
) {
    var item by remember { mutableStateOf<Obj?>(null) }
    var file by remember { mutableStateOf<Obj?>(null) }
    var continuation by remember { mutableStateOf<Obj?>(null) }
    var error by remember { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    var audio by rememberSaveable { mutableIntStateOf(-2) }
    var sub by rememberSaveable { mutableIntStateOf(-2) }
    var season by rememberSaveable { mutableStateOf<Int?>(null) }
    var seasons by remember { mutableStateOf(listOf<Obj>()) }
    var seasonLimit by rememberSaveable { mutableIntStateOf(48) }
    var related by remember { mutableStateOf(listOf<Obj>()) }
    var childSelected by rememberSaveable { mutableStateOf(false) }
    val state = rememberScrollState()
    val tabsFocus = remember { FocusRequester() }
    var optionsFile by rememberSaveable { mutableStateOf<Int?>(null) }
    LaunchedEffect(retry, seasonLimit) {
        error = false
        try {
            val detail = api.get(if (isFile) "media/$id" else "items/$id")
            val type = detail.str("kind")
            val next =
                if (detail.isContainer) api.get("items/$id/continuation?mode=continue") else null
            val choice = detail.playbackTarget(next, isFile)
            val media = if (isFile) detail else choice?.let { api.get("media/${it.fileId}") }
            if (type == "series" && detail.str("episode_layout") != "direct") {
                val loaded = api.detailRows("parent_id=$id&kind=season", seasonLimit)
                val preferred = season ?: next?.obj("item")?.int("parent_id")
                val extra =
                    if (
                        preferred != null &&
                            preferred != id &&
                            loaded.none { it.int("id") == preferred }
                    ) {
                        try {
                            api.get("items/$preferred").takeIf {
                                it.str("kind") == "season" && it.int("parent_id") == id
                            }
                        } catch (e: CancellationException) {
                            throw e
                        } catch (_: Exception) {
                            null
                        }
                    } else null
                seasons = loaded + listOfNotNull(extra)
            }
            if (optionsFile != choice?.fileId) {
                audio = -2
                sub = -2
                optionsFile = choice?.fileId
            }
            file = media
            continuation = next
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
    val playback = d.playbackTarget(continuation, isFile)
    val pos = playback?.positionMs ?: 0L
    val container = d.isContainer
    val isCollection = d.str("kind") == "collection"
    val collection = d.list("collections").firstOrNull()
    LaunchedEffect(collection) {
        if (collection != null && d.str("kind") == "movie") {
            try {
                related = api.rows("items?collection_id=${collection.int("id")}&limit=24")
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                related = emptyList()
            }
        }
    }
    val cast = remember(d) { d.cast() }
    val scope = rememberCoroutineScope()
    var ratingPending by remember { mutableStateOf(false) }
    fun rate(stars: Int) {
        if (ratingPending) return
        ratingPending = true
        scope.launch {
            try {
                val value =
                    if (stars == 0) kotlinx.serialization.json.JsonNull
                    else kotlinx.serialization.json.JsonPrimitive(stars)
                val result = api.call("profile/ratings/$id", json("stars" to value), "PUT") as Obj
                item = Obj((item ?: d) + ("my_rating" to result.getValue("stars")))
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                android.widget.Toast.makeText(
                        api.context,
                        R.string.error,
                        android.widget.Toast.LENGTH_SHORT,
                    )
                    .show()
            } finally {
                ratingPending = false
            }
        }
    }
    val selectedSeason = d.seasonFor(seasons, season, continuation?.obj("item"))
    val start: ((Long) -> Unit)? = playback?.let { choice ->
        { at ->
            childSelected = false
            play(if (isFile) 0 else choice.item.int("id")!!, choice.fileId, at, audio, sub)
        }
    }
    CompositionLocalProvider(
        androidx.compose.foundation.gestures.LocalBringIntoViewSpec provides DetailScroll
    ) {
        Column(
            Modifier.fillMaxSize().verticalScroll(state).padding(bottom = 32.dp),
            verticalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            DetailIntro(api, d) {
                Box(Modifier.padding(start = 24.dp)) {
                    CatalogueButton(
                        tr(R.string.back),
                        if (f == null && !childSelected) Modifier.initialFocus() else Modifier,
                        icon = Glyph.Arrow,
                        tab = true,
                        onClick = back,
                    )
                }
                Row(
                    Modifier.padding(horizontal = 34.dp),
                    horizontalArrangement = Arrangement.spacedBy(32.dp),
                ) {
                    Box(
                        Modifier.width(186.dp)
                            .aspectRatio(if (d.str("kind") == "episode") 16f / 9 else 2f / 3)
                            .clip(Corners)
                            .background(Panel)
                    ) {
                        AsyncImage(
                            api.image(d.poster),
                            null,
                            Modifier.fillMaxSize(),
                            contentScale = ContentScale.Crop,
                        )
                        if (d.str("watched") == "true")
                            Box(
                                Modifier.align(Alignment.TopEnd)
                                    .padding(7.dp)
                                    .background(Blue, Corners)
                                    .padding(3.dp)
                            ) {
                                Symbol(Glyph.Check, Color.White)
                            }
                        PosterProgress(d)
                    }
                    Column(
                        Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(16.dp),
                    ) {
                        DetailHeading(d, f, isFile, ::rate)
                        DetailActions(
                            api,
                            d,
                            isFile,
                            pos,
                            !childSelected,
                            start,
                            { play(0, it, 0, -2, -2) },
                        ) {
                            retry++
                        }
                        if (d.str("tagline").isNotBlank())
                            Text(
                                d.str("tagline"),
                                fontSize = 15.sp,
                                fontStyle = androidx.compose.ui.text.font.FontStyle.Italic,
                                color = Color(0xffd1d5db),
                            )
                        if (d.str("overview").isNotBlank())
                            Text(
                                d.str("overview"),
                                Modifier.widthIn(max = 768.dp),
                                color = Color(0xffd1d5db),
                                fontSize = 14.sp,
                                lineHeight = 28.sp,
                            )
                        if (container)
                            ContainerOptions(
                                continuation,
                                playback,
                                f,
                                audio,
                                sub,
                                { audio = it },
                                { sub = it },
                                tabsFocus.takeIf { seasons.isNotEmpty() },
                                open,
                            )
                        else if (f != null)
                            TrackButtons(f, audio, sub, { audio = it }, { sub = it })
                        d.int("series_id")
                            ?.takeIf { it != id }
                            ?.let { series ->
                                CatalogueButton(tr(R.string.series_link), tab = true) {
                                    open(json("item_id" to series))
                                }
                            }
                    }
                }
            }
            if (container)
                Column(
                    Modifier.padding(horizontal = 34.dp),
                    verticalArrangement = Arrangement.spacedBy(18.dp),
                ) {
                    Text(
                        tr(if (isCollection) R.string.collection_titles else R.string.episode),
                        fontWeight = FontWeight.Bold,
                        fontSize = 18.sp,
                    )
                    if (seasons.isNotEmpty())
                        LazyRow(
                            Modifier.fillMaxWidth()
                                .focusRequester(tabsFocus)
                                .focusRestorer()
                                .focusGroup(),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                        ) {
                            val tabs =
                                seasons.map { it.int("id")!! to it.title } +
                                    if (d.str("episode_layout") == "mixed")
                                        listOf(
                                            id to api.context.getString(R.string.direct_episodes)
                                        )
                                    else emptyList()
                            items(tabs) { (value, label) ->
                                CatalogueButton(
                                    label,
                                    Modifier,
                                    tab = true,
                                    active = selectedSeason == value,
                                ) {
                                    if (selectedSeason != value) {
                                        season = value
                                        childSelected = false
                                    }
                                }
                            }
                            if (seasons.size >= seasonLimit)
                                item {
                                    CatalogueButton(tr(R.string.more)) { seasonLimit += 48 }
                                }
                        }
                }
            if (container && selectedSeason != null)
                key(selectedSeason) {
                    ContainerGrid(
                        api,
                        selectedSeason,
                        isCollection,
                        retry,
                        tabsFocus.takeIf { seasons.isNotEmpty() },
                        childSelected,
                    ) {
                        childSelected = true
                        open(it)
                    }
                }
            if (cast.isNotEmpty()) CastRow(api, cast)
            if (related.isNotEmpty() && collection != null)
                Column {
                    var titleFocused by remember { mutableStateOf(false) }
                    val tint = if (titleFocused) Highlight else Color.White
                    Row(
                        Modifier.padding(start = 26.dp)
                            .onFocusChanged { titleFocused = it.isFocused }
                            .border(
                                2.dp,
                                if (titleFocused) Highlight else Color.Transparent,
                                Corners,
                            )
                            .clip(Corners)
                            .clickable { open(json("item_id" to collection.int("id"))) }
                            .padding(8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text(
                            collection.title,
                            color = tint,
                            fontSize = 20.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Symbol(Glyph.Right, tint, 16.dp)
                    }
                    Shelf(api, "", related, restore = childSelected) {
                        if (it.int("id") != d.int("id")) {
                            childSelected = true
                            open(it)
                        }
                    }
                }
        }
    }
}

@Composable
private fun DetailIntro(api: Api, item: Obj, content: @Composable ColumnScope.() -> Unit) {
    Box(Modifier.fillMaxWidth()) {
        AsyncImage(
            api.image(item.str("backdrop_url")),
            null,
            Modifier.matchParentSize().alpha(.2f),
            alignment = Alignment.TopCenter,
            contentScale = ContentScale.Crop,
        )
        Box(
            Modifier.matchParentSize()
                .background(
                    Brush.verticalGradient(listOf(Color.Transparent, Night.copy(.6f), Night))
                )
        )
        Column(
            Modifier.fillMaxWidth().padding(top = 5.dp, bottom = 22.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
            content = content,
        )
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
    nextFocus: FocusRequester? = null,
    onMenuHeight: (Int) -> Unit = {},
) {
    @Composable
    fun Options() {
        if (!compact)
            TrackLine(Glyph.VideoTrack, tr(R.string.info_video)) {
                TrackField(
                    file.track("video")?.videoLabel().orEmpty().ifBlank {
                        tr(R.string.track_unknown)
                    }
                )
            }
        val locale = androidx.compose.ui.platform.LocalConfiguration.current.locales[0]
        val unknown = tr(R.string.track_unknown)
        val forced = tr(R.string.track_forced)
        val full = tr(R.string.track_full)
        val commentary = tr(R.string.track_commentary)
        for (kind in listOf("audio", "subtitle")) {
            val tracks = file.list("${kind}_tracks")
            if (tracks.isEmpty() && compact) continue
            val isAudio = kind == "audio"
            val resources = androidx.compose.ui.platform.LocalResources.current
            val ids =
                remember(tracks, locale, kind) {
                    tracks.map {
                        it.index to
                            if (isAudio)
                                it.audioLabel(locale).ifBlank {
                                    resources.getString(R.string.track_audio_number, it.index)
                                }
                            else it.subtitleLabel(locale, unknown, forced, full, commentary)
                    }
                }
            if (!compact && isAudio && ids.isEmpty()) {
                TrackLine(Glyph.AudioTrack, tr(R.string.audio)) { TrackField(unknown) }
                continue
            }
            val choices = if (isAudio) ids else listOf(-1 to tr(R.string.off)) + ids
            val selected =
                when (val value = if (isAudio) audio else sub) {
                    -2 ->
                        file.int("default_${kind}_stream_index")
                            ?: (if (isAudio) file.track("audio")?.index else null)
                            ?: choices.first().first
                    else -> value
                }
            val label =
                if (compact)
                    tr(if (isAudio) R.string.audio else R.string.subtitles) + "  (${ids.size})"
                else choices.firstOrNull { it.first == selected }?.second ?: tr(R.string.off)
            val icon = if (isAudio) Glyph.Audio else Glyph.Captions
            @Composable
            fun Menu() {
                ChoiceMenu(
                    label,
                    icon,
                    choices,
                    selected,
                    if (compact) Modifier.widthIn(max = 150.dp)
                    else
                        Modifier.focusProperties {
                            if (
                                nextFocus != null &&
                                    (!isAudio || file.list("subtitle_tracks").isEmpty())
                            )
                                down = nextFocus
                        },
                    onMenuHeight,
                    flags = remember(tracks) { tracks.associate { it.index to it.flagRegion() } },
                    field = !compact,
                    choose = if (isAudio) pickAudio else pickSub,
                )
            }
            if (compact) Menu()
            else
                TrackLine(
                    if (isAudio) Glyph.AudioTrack else Glyph.SubtitleTrack,
                    tr(if (isAudio) R.string.audio else R.string.subtitles),
                ) {
                    Menu()
                }
        }
    }
    if (compact) Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) { Options() }
    else
        Column(Modifier.widthIn(max = 672.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Options()
        }
}
