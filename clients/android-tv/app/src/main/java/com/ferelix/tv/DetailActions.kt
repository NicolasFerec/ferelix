package com.ferelix.tv

import android.content.Intent
import android.widget.Toast
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.*
import androidx.core.net.toUri
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

@Composable
fun Stars(rating: Int, choose: (Int) -> Unit) {
    var preview by remember { mutableIntStateOf(0) }
    Row(Modifier.focusGroup()) {
        for (star in 1..5) {
            val label =
                if (star == rating) tr(R.string.clear_rating)
                else tr(R.string.your_rating) + " $star/5"
            val filled = star <= (if (preview > 0) preview else rating)
            Box(
                Modifier.size(24.dp)
                    .onFocusChanged {
                        if (it.isFocused) preview = star else if (preview == star) preview = 0
                    }
                    .semantics {
                        contentDescription = label
                        selected = star == rating
                    }
                    .border(1.dp, if (preview == star) Highlight else Color.Transparent, Corners)
                    .clickable { choose(if (star == rating) 0 else star) },
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    if (filled) "★" else "☆",
                    modifier = Modifier.offset(y = (-3).dp),
                    fontSize = 19.sp,
                    color = if (filled) Color(0xffffbf2f) else Muted,
                )
            }
        }
    }
}

@Composable
fun DetailActions(
    api: Api,
    item: Obj,
    isFile: Boolean,
    pos: Long,
    initial: Boolean,
    start: ((Long) -> Unit)?,
    trailer: (Int) -> Unit,
    refresh: () -> Unit,
) {
    val context = api.context
    val id = item.int("id")!!
    val saved = item.str("in_watchlist") == "true"
    val watched = item.str("watched") == "true"
    val bulk = item.str("kind") in setOf("series", "season", "collection")
    val scope = rememberCoroutineScope()
    var pending by remember { mutableStateOf(false) }
    var preview by remember { mutableStateOf<Obj?>(null) }
    fun mutate(block: suspend () -> Unit) {
        if (pending) return
        pending = true
        scope.launch {
            try {
                block()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Toast.makeText(context, R.string.error, Toast.LENGTH_SHORT).show()
                refresh()
            } finally {
                pending = false
            }
        }
    }
    fun mark(token: String? = null) = mutate {
        if (bulk) {
            val result =
                api.call(
                        "items/$id/watch-state/bulk",
                        json(
                            "watched" to !watched,
                            "preview" to (token == null),
                            "revision_token" to token,
                        ),
                    )
                    .jsonObject
            if (token == null) {
                preview = result
                return@mutate
            }
        } else
            api.call(
                "items/$id/watch-state",
                json("watched" to !watched, "expected_revision" to item.int("state_revision")),
                "PUT",
            )
        refresh()
    }
    val watchLabel = tr(if (watched) R.string.mark_unseen else R.string.mark_seen)
    preview?.let { result ->
        AlertDialog(
            shape = Corners,
            onDismissRequest = { preview = null },
            title = { Text(watchLabel) },
            text = {
                val count = result.int("count") ?: 0
                Text(pluralStringResource(R.plurals.confirm_change, count, count))
            },
            dismissButton = {
                TextButton({ preview = null }, Modifier.initialFocus(), shape = Corners) {
                    Text(tr(R.string.cancel))
                }
            },
            confirmButton = {
                TextButton(
                    shape = Corners,
                    onClick = {
                        preview = null
                        mark(result.str("revision_token"))
                    },
                ) {
                    Text(tr(R.string.confirm))
                }
            },
        )
    }
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(9.dp),
    ) {
        if (start != null) {
            CatalogueButton(
                tr(item.playLabel(pos > 0)) +
                    if (pos > 0 && !item.isContainer) "  " + clock(pos) else "",
                if (initial) Modifier.initialFocus() else Modifier,
                Glyph.Play,
                primary = true,
            ) {
                start(pos)
            }
            if (pos > 0)
                CatalogueButton(tr(R.string.restart), icon = Glyph.Restart, iconOnly = true) {
                    start(0)
                }
        } else if (!item.isContainer) Text(tr(R.string.unavailable), color = Muted)
        item.obj("trailer")?.let { clip ->
            CatalogueButton(tr(R.string.trailer), icon = Glyph.Trailer, iconOnly = true) {
                val file = clip.int("media_file_id")
                if (file != null) trailer(file)
                else {
                    val uri = clip.str("url").toUri()
                    try {
                        require(uri.scheme == "https")
                        context.startActivity(
                            Intent(Intent.ACTION_VIEW, uri).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                        )
                    } catch (e: Exception) {
                        Toast.makeText(context, R.string.no_trailer_app, Toast.LENGTH_SHORT).show()
                    }
                }
            }
        }
        item.watchlistPath(isFile)?.let { path ->
            CatalogueButton(
                tr(if (saved) R.string.remove_title else R.string.save_title),
                icon = if (saved) Glyph.Minus else Glyph.Plus,
                iconOnly = true,
                active = saved,
            ) {
                mutate {
                    api.updateWatchlist(path, !saved, item.str("metadata_locale"))
                    refresh()
                }
            }
        }
        if (!isFile)
            CatalogueButton(watchLabel, icon = Glyph.Seen, iconOnly = true, active = watched) {
                mark()
            }
        if (pending) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
    }
}
