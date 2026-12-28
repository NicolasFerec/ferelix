package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import java.net.URLEncoder
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

@Composable
internal fun ReaderProfile(
    api: Api,
    username: String,
    open: (Obj) -> Unit,
    devices: () -> Unit,
    edit: () -> Unit,
) {
    var page by remember { mutableIntStateOf(0) }
    var entries by remember { mutableStateOf(emptyList<Obj>()) }
    var favorites by remember { mutableStateOf<List<Obj>?>(null) }
    var more by remember { mutableStateOf(false) }
    var removing by remember { mutableStateOf<Obj?>(null) }
    var busy by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    var retry by remember { mutableIntStateOf(0) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(page, retry, api.catalogueRevision) {
        failed = false
        try {
            val offset = page * 30
            val rows = coroutineScope {
                val history = async { api.rows("profile/activity?limit=31&offset=$offset") }
                if (offset == 0) {
                    val tastes = api.get("profile/tastes")
                    favorites =
                        withContext(Dispatchers.Default) {
                            tastes.list("titles").mapNotNull { it.workCard() }
                        }
                }
                history.await()
            }
            entries =
                (if (page == 0) rows.take(30) else entries + rows.take(30)).distinctBy {
                    it.str("kind") + it.obj("item")?.str("id")
                }
            more = rows.size > 30
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
        }
    }
    fun update(entry: Obj, stars: Int?) {
        if (busy) return
        val card = entry.obj("item") ?: return
        busy = true
        scope.launch {
            try {
                val id = card.int("id")
                if (entry.str("kind") == "rating")
                    api.call(card.ratingPath(), ratingPayload(stars), "PUT")
                else
                    api.call(
                        "items/$id/watch-state",
                        json("watched" to false, "expected_revision" to card.int("state_revision")),
                        "PUT",
                    )
                page = 0
                api.catalogueRevision++
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                failed = true
            } finally {
                busy = false
            }
        }
    }
    var settings by remember { mutableStateOf(false) }
    if (settings) {
        val url = api.server.trimEnd('/') + "/settings"
        AlertDialog(
            onDismissRequest = { settings = false },
            shape = Corners,
            title = { Text(tr(R.string.edit_account)) },
            text = {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Image(remember(url) { qr(url) }, url, Modifier.size(176.dp))
                    Text(url, fontSize = 13.sp)
                }
            },
            confirmButton = {
                CatalogueButton(tr(R.string.close), Modifier.initialFocus()) { settings = false }
            },
        )
    }
    removing?.let { entry ->
        AlertDialog(
            onDismissRequest = { removing = null },
            shape = Corners,
            title = { Text(tr(R.string.remove_activity)) },
            text = { Text(entry.obj("item")?.str("title").orEmpty()) },
            confirmButton = {
                CatalogueButton(tr(R.string.confirm)) {
                    removing = null
                    update(entry, null)
                }
            },
            dismissButton = {
                CatalogueButton(tr(R.string.cancel), Modifier.initialFocus()) { removing = null }
            },
        )
    }
    var mine by remember { mutableStateOf(false) }
    if (mine) IssueSheet(api, null, null) { mine = false }
    val list = androidx.compose.foundation.lazy.rememberLazyListState()
    LazyColumn(
        Modifier.fillMaxSize().revealTopOnFocus(list),
        state = list,
        contentPadding = PaddingValues(vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            FlowRow(
                Modifier.fillMaxWidth().padding(horizontal = if (mobile()) 14.dp else 32.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text(
                    username,
                    if (mobile()) Modifier.fillMaxWidth() else Modifier.weight(1f),
                    fontSize = 24.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                )
                CatalogueButton(
                    tr(R.string.community_mine),
                    icon = Glyph.Report,
                    iconOnly = true,
                    onClick = { mine = true },
                )
                CatalogueButton(
                    tr(R.string.devices),
                    Modifier.padding(end = 12.dp),
                    onClick = devices,
                )
                CatalogueButton(tr(R.string.edit_account), Modifier.padding(end = 12.dp)) {
                    settings = true
                }
                CatalogueButton(
                    tr(R.string.edit_favorites),
                    Modifier.initialFocus(),
                    onClick = edit,
                )
            }
        }
        val saved = favorites
        if (saved == null && !failed) {
            item { ShelfSkeleton() }
            item { SkeletonLine(.25f, 24.sp, Modifier.padding(start = 32.dp)) }
            items(4) { SkeletonLine(.44f, 32.sp, Modifier.padding(start = 32.dp)) }
            return@LazyColumn
        }
        if (!saved.isNullOrEmpty()) item { Shelf(api, tr(R.string.favorites), saved, open = open) }
        item {
            Text(
                tr(R.string.activity),
                Modifier.padding(start = 32.dp),
                fontSize = 19.sp,
                fontWeight = FontWeight.Bold,
            )
        }
        items(entries, key = { it.str("kind") + it.obj("item")?.str("id") }) { entry ->
            val card = entry.obj("item") ?: return@items
            val rating = entry.str("kind") == "rating"
            val date =
                releaseDate(
                    entry.str("date").take(10),
                    androidx.compose.ui.platform.LocalConfiguration.current.locales[0],
                )
            val title =
                listOf(entry.str("series_title"), card.str("title"))
                    .filter { it.isNotBlank() }
                    .joinToString(" · ")
            FlowRow(
                Modifier.fillMaxWidth().padding(horizontal = if (mobile()) 14.dp else 32.dp),
                itemVerticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Column(if (mobile()) Modifier.fillMaxWidth() else Modifier.weight(1f)) {
                    TextLink(title) { open(card) }
                    val label =
                        when (entry.str("kind")) {
                            "partial" -> tr(R.string.partial)
                            "rating" -> tr(R.string.your_rating)
                            else -> tr(R.string.watched)
                        }
                    Text("$label · $date", color = Muted, fontSize = 12.sp)
                }
                if (rating)
                    Stars(entry.num("stars").toInt()) {
                        if (it == 0) removing = entry else update(entry, it)
                    }
                CatalogueButton(tr(R.string.remove_activity), icon = Glyph.Minus, iconOnly = true) {
                    removing = entry
                }
            }
        }
        if (failed || more)
            item {
                CatalogueButton(
                    tr(if (failed) R.string.retry else R.string.more),
                    Modifier.padding(start = 32.dp),
                ) {
                    if (failed) retry++
                    else {
                        more = false
                        page++
                    }
                }
            }
    }
}

@Composable
internal fun FavoriteEditor(api: Api, close: () -> Unit) {
    var revision by remember { mutableStateOf<Int?>(null) }
    val selected = remember { mutableStateMapOf<String, Obj>() }
    var query by remember { mutableStateOf("") }
    var kind by remember { mutableIntStateOf(0) }
    var pending by remember(query, kind) { mutableStateOf(true) }
    var results by remember(query, kind) { mutableStateOf(emptyList<Obj>()) }
    var page by remember(query, kind) { mutableIntStateOf(1) }
    var more by remember(query, kind) { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val kinds = listOf("all", "movie", "series")
    LaunchedEffect(query, kind, page) {
        failed = false
        try {
            if (revision == null) {
                val data = api.get("profile/tastes")
                selected.putAll(data.list("titles").associateBy { it.str("key") })
                revision = data.int("revision")
            }
            if (query.isNotBlank()) delay(300)
            val data =
                api.get(
                    "profile/search?language=${api.language}&q=${URLEncoder.encode(query.trim(),"UTF-8")}&kind=${kinds[kind]}&page=$page"
                )
            results = (results + data.list("titles")).distinctBy { it.str("key") }
            more = data.str("has_more") == "true" && page < 500
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
        } finally {
            pending = false
        }
    }
    Column(
        Modifier.fillMaxSize().padding(readerInset, 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        FlowRow(
            itemVerticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            OutlinedTextField(
                query,
                { query = it.take(120) },
                (if (mobile()) Modifier.fillMaxWidth() else Modifier.weight(1f))
                    .initialFocus()
                    .remoteInput(),
                singleLine = true,
                placeholder = { Text(tr(R.string.search)) },
            )
            val labels = listOf(tr(R.string.all), tr(R.string.card_movie), tr(R.string.card_series))
            ChoiceMenu(
                labels[kind],
                null,
                labels.mapIndexed { i, s -> i to s },
                kind,
                field = true,
            ) {
                kind = it
            }
            CatalogueButton(tr(R.string.cancel)) { if (!saving) close() }
            CatalogueButton(tr(R.string.save_changes) + " (${selected.size})", primary = true) {
                if (!saving && revision != null) {
                    saving = true
                    scope.launch {
                        try {
                            api.call(
                                "profile/tastes",
                                json(
                                    "revision" to revision,
                                    "titles" to JsonArray(selected.values.toList()),
                                ),
                                "PUT",
                            )
                            close()
                        } catch (e: CancellationException) {
                            throw e
                        } catch (_: Exception) {
                            failed = true
                        } finally {
                            saving = false
                        }
                    }
                }
            }
        }
        if (failed) Text(tr(R.string.error), color = Muted)
        if (saving) LinearProgressIndicator()
        else
            key(query, kind) {
                val columns = gridColumns()
                LazyVerticalGrid(
                    GridCells.Fixed(columns),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                    horizontalArrangement = readerColumns,
                ) {
                    if (query.isBlank() && selected.isNotEmpty())
                        item(span = { GridItemSpan(maxLineSpan) }) {
                            Shelf(
                                api,
                                tr(R.string.favorites),
                                selected.values.mapNotNull { it.workCard() },
                                selectOnly = true,
                            ) {
                                selected.remove(it.str("key"))
                            }
                        }
                    if (pending && results.isEmpty()) items(columns * 3) { PosterSkeleton() }
                    items(results, key = { it.str("key") }) { row ->
                        val id = row.str("key")
                        val card = row.workCard() ?: return@items
                        Box {
                            Poster(api, card, selectOnly = true) {
                                if (selected.remove(id) == null) selected[id] = row
                            }
                            if (id in selected)
                                Box(
                                    Modifier.align(Alignment.TopEnd)
                                        .padding(8.dp)
                                        .background(Blue, Corners)
                                        .padding(5.dp)
                                ) {
                                    Symbol(Glyph.Check, Color.White)
                                }
                        }
                    }
                    if (more)
                        item(span = { GridItemSpan(maxLineSpan) }) {
                            LaunchedEffect(page) {
                                more = false
                                page++
                            }
                            LinearProgressIndicator()
                        }
                }
            }
    }
}
