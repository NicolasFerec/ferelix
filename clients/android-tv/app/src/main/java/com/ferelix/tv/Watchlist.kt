package com.ferelix.tv

import androidx.compose.foundation.focusable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.text.font.FontWeight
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
}

@Composable
fun Watchlist(api: Api, open: (Obj) -> Unit) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    var data by remember { mutableStateOf<Obj?>(null) }
    var retry by remember { mutableIntStateOf(0) }
    var error by remember { mutableStateOf(false) }
    var remove by remember { mutableStateOf<Obj?>(null) }
    var busy by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(page, retry) {
        error = false
        data = null
        try {
            data = api.get("users/me/watchlist-page?skip=${page*48}&limit=48")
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
    if (error) return Failure { retry++ }
    val result = data ?: return Busy()
    val available =
        result.list("available").mapNotNull { it.obj("card") }.map { it.obj("item") ?: it }
    val unavailable = result.list("unavailable").mapNotNull { it.obj("card") }
    key(page) {
        LazyColumn(
            Modifier.fillMaxSize(),
            contentPadding = PaddingValues(vertical = 22.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            item {
                Text(
                    tr(R.string.watchlist),
                    Modifier.padding(start = 34.dp),
                    fontSize = 26.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
            if (available.isNotEmpty())
                item { Shelf(api, tr(R.string.available), available, true, open = open) }
            if (unavailable.isNotEmpty())
                item {
                    Shelf(
                        api,
                        tr(R.string.not_available),
                        unavailable,
                        available.isEmpty(),
                        restore = available.isEmpty(),
                    ) {
                        remove = it
                    }
                }
            if (available.isEmpty() && unavailable.isEmpty())
                item {
                    Text(
                        tr(R.string.empty_list),
                        Modifier.padding(start = 34.dp).initialFocus().focusable(),
                        color = Muted,
                    )
                }
            item {
                Row(
                    Modifier.padding(start = 34.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    if (page > 0) CatalogueButton(tr(R.string.previous_page)) { page-- }
                    if (result.str("has_more") == "true")
                        CatalogueButton(tr(R.string.next_page)) { page++ }
                }
            }
        }
    }
    remove?.let { card ->
        AlertDialog(
            shape = Corners,
            onDismissRequest = { remove = null },
            title = { Text(card.str("title")) },
            text = { Text(tr(R.string.remove_title)) },
            dismissButton = {
                TextButton({ remove = null }, Modifier.initialFocus(), shape = Corners) {
                    Text(tr(R.string.cancel))
                }
            },
            confirmButton = {
                TextButton(
                    shape = Corners,
                    onClick = {
                        if (!busy)
                            scope.launch {
                                busy = true
                                try {
                                    api.updateWatchlist(
                                        "users/me/followed/${card.str("kind")}/${card.int("tmdb_id")}",
                                        false,
                                        "",
                                    )
                                    retry++
                                } catch (e: CancellationException) {
                                    throw e
                                } catch (e: Exception) {
                                    error = true
                                } finally {
                                    busy = false
                                    remove = null
                                }
                            }
                    },
                ) {
                    Text(tr(R.string.confirm))
                }
            },
        )
    }
}
