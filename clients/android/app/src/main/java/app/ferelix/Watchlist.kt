package app.ferelix

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import androidx.compose.ui.unit.*
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

fun Obj.watchlistPath(isFile: Boolean): String? {
    val kind = str("kind")
    val followed =
        int("followed_tmdb_id") ?: if (kind == "series") obj("provider_ids")?.int("tmdb") else null
    if (followed != null && kind in listOf("movie", "series"))
        return "users/me/followed/$kind/$followed"
    val media = if (isFile) int("id") else int("playable_file_id")
    return media?.let { "users/me/watchlist/$it" }
}

suspend fun Api.updateWatchlist(path: String, save: Boolean, locale: String) {
    val language =
        if (
            save &&
                path.startsWith("users/me/followed/") &&
                locale.matches(Regex("[a-z]{2,3}(-[A-Z]{2})?"))
        )
            "?language=$locale"
        else ""
    val result = call(path + language, if (save) json() else null, if (save) "PUT" else "DELETE")
    val saved =
        if (result is Obj) result.str("in_watchlist").toBooleanStrict()
        else result.jsonPrimitive.boolean
    check(saved == save)
    watchlistRevision++
}

// Keep the local detail destination separate from the provider identity used for receipts.
internal fun Obj.watchlistCard(): Obj {
    val item = obj("item") ?: return this
    if (str("new_arrival") != "true") return item
    return Obj(item + json("arrival_tmdb_id" to int("tmdb_id")))
}

internal fun Obj.arrivalReceipt(): String? {
    val id = int("arrival_tmdb_id")?.takeIf { it > 0 } ?: return null
    val kind = str("kind").takeIf { it == "movie" || it == "series" } ?: return null
    return "users/me/followed/$kind/$id/seen"
}

@Composable
internal fun arrivalCount(api: Api, playing: Boolean): Int {
    val owner = LocalLifecycleOwner.current
    var count by remember(api) { mutableIntStateOf(0) }
    LaunchedEffect(api, owner, api.watchlistRevision, playing) {
        if (playing) return@LaunchedEffect
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (isActive) {
                try {
                    count = api.get("users/me/followed?limit=0").int("arrivals") ?: count
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    // Preserve the last confirmed count until the next foreground refresh.
                }
                delay(60_000)
            }
        }
    }
    return count
}

@Composable
internal fun ArrivalBadge(count: Int, modifier: Modifier) {
    if (count <= 0) return
    val label = pluralStringResource(R.plurals.watchlist_arrivals, count, count)
    Badge(modifier.clearAndSetSemantics { contentDescription = label }, containerColor = Blue) {
        Text(if (count > 99) "99+" else count.toString(), color = Color.White, fontSize = 11.sp)
    }
}

@Composable
fun Watchlist(api: Api, open: (Obj) -> Unit, header: SectionHeader) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    var data by remember { mutableStateOf<Obj?>(null) }
    var retry by remember { mutableIntStateOf(0) }
    var error by remember { mutableStateOf(false) }
    val sorts =
        listOf(
            "added" to tr(R.string.added),
            "added_asc" to tr(R.string.old_added),
            "release" to tr(R.string.release),
            "release_asc" to tr(R.string.old_release),
            "title" to tr(R.string.title),
            "title_desc" to tr(R.string.title_desc),
        )
    var sort by rememberSaveable { mutableIntStateOf(0) }
    LaunchedEffect(page, retry, sort, api.catalogueRevision) {
        error = false
        data = null
        try {
            data =
                api.get(
                    "users/me/watchlist-page?sort=${sorts[sort].first}&skip=${page*48}&limit=48"
                )
            if (
                page > 0 &&
                    data!!.list("available").isEmpty() &&
                    data!!.list("unavailable").isEmpty()
            )
                page--
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = true
        }
    }
    val result = data
    val available =
        result
            ?.list("available")
            .orEmpty()
            .mapNotNull { it.obj("card") }
            .map { it.watchlistCard() }
    val unavailable = result?.list("unavailable").orEmpty().mapNotNull { it.obj("card") }
    val sortMenu: @Composable () -> Unit = {
        Text(tr(R.string.sort), color = Muted, fontSize = 13.sp)
        ChoiceMenu(
            sorts[sort].second, null, sorts.mapIndexed { i, s -> i to s.second }, sort,
            modifier = Modifier.widthIn(max = 180.dp), field = true, menuWidth = 220.dp,
        ) {
            sort = it
            page = 0
        }
    }
    val pages: @Composable () -> Unit = {
        if (page > 0) CatalogueButton(tr(R.string.previous_page)) { page-- }
        if (result?.str("has_more") == "true") CatalogueButton(tr(R.string.next_page)) { page++ }
    }
    val touch = mobile()
    val availableLabel = tr(R.string.available)
    val missingLabel = tr(R.string.not_available)
    val shelves = buildList {
        if (available.isNotEmpty()) add(ShelfData("available", availableLabel, available))
        if (unavailable.isNotEmpty()) add(ShelfData("unavailable", missingLabel, unavailable))
    }
    if (touch) header(null)
    else header {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            sortMenu()
            pages()
        }
    }
    if (error) return Failure { retry++ }
    key(page, sort) {
        val list = rememberLazyListState()
        if (!touch) {
            var last by rememberSaveable { mutableStateOf("") }
            when {
                result == null -> CatalogueSkeleton()
                shelves.isEmpty() -> Text(tr(R.string.empty_list), Modifier.padding(34.dp), color = Muted)
                else -> CatalogueShelves(api, shelves, list, homePadding) { row, preview ->
                    val restore = row.key == (last.takeIf { key -> shelves.any { it.key == key } } ?: shelves.first().key)
                    Shelf(api, row.name, row.cards, focusFirst = restore, restore = restore, preview = preview) {
                        last = row.key
                        open(it)
                    }
                }
            }
        } else LazyColumn(
            Modifier.fillMaxSize().revealTopOnFocus(list, firstControl = 1),
            state = list,
            contentPadding = PaddingValues(vertical = 22.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            item {
                Text(tr(R.string.watchlist), Modifier.padding(start = 16.dp),
                    fontSize = 26.sp, fontWeight = FontWeight.Bold)
            }
            item {
                Row(Modifier.padding(start = 16.dp).touchScroll(), verticalAlignment = Alignment.CenterVertically) {
                    sortMenu()
                }
            }
            if (result == null) {
                items(2) { ShelfSkeleton() }
                return@LazyColumn
            }
            items(shelves, key = { it.key }) { row -> Shelf(api, row.name, row.cards, open = open) }
            if (shelves.isEmpty()) item {
                Text(tr(R.string.empty_list), Modifier.padding(start = 16.dp), color = Muted)
            }
            item {
                Row(Modifier.padding(start = 16.dp).touchScroll(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    pages()
                }
            }
        }
    }
}
