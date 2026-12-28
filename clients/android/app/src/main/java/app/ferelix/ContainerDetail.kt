package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale
import kotlinx.coroutines.CancellationException

val Obj.isContainer
    get() = str("kind") in setOf("series", "season", "collection")

// Browsing a season must never change what the main play button starts.
data class DetailPlayback(val item: Obj, val fileId: Int, val positionMs: Long)

fun Obj.playbackTarget(continuation: Obj?, isFile: Boolean = false): DetailPlayback? {
    if (isContainer) {
        if (continuation?.str("status") != "ready") return null
        val target = continuation.obj("item") ?: return null
        val file =
            target.int("playable_file_id") ?: continuation.int("media_file_id") ?: return null
        if (target.int("id") == null) return null
        return DetailPlayback(target, file, (continuation.num("position_seconds") * 1000).toLong())
    }
    val file = if (isFile) int("id") else int("playable_file_id")
    val view = if (isFile) obj("user_view") else this
    val position =
        view?.takeIf { it.str("resume_active") == "true" }?.num("position_seconds") ?: 0.0
    return DetailPlayback(this, file ?: return null, (position * 1000).toLong())
}

fun Obj.playLabel(resume: Boolean) =
    when {
        resume -> R.string.continue_play
        num("watched_episode_count") > 0 || num("watched_member_count") > 0 ->
            R.string.continue_next
        else -> R.string.play
    }

fun Obj.seasonFor(seasons: List<Obj>, selected: Int?, episode: Obj?): Int? {
    if (str("kind") != "series" || str("episode_layout") == "direct") return int("id")
    for (candidate in listOfNotNull(selected, episode?.int("parent_id"))) {
        if (
            (candidate == int("id") && str("episode_layout") == "mixed") ||
                seasons.any { it.int("id") == candidate }
        )
            return candidate
    }
    val number = episode?.int("season_number")
    return seasons.firstOrNull { number != null && it.int("season_number") == number }?.int("id")
        ?: seasons.firstOrNull { it.num("season_number") > 0 }?.int("id")
        ?: seasons.firstOrNull()?.int("id")
}

internal fun Obj.upcomingEpisodeDate(locale: Locale): String? {
    if (str("status") != "upcoming") return null
    val episode = obj("item")?.takeIf { it.str("kind") == "episode" } ?: return null
    return runCatching {
        LocalDate.parse(episode.str("release_date"))
            .format(DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG).withLocale(locale))
    }.getOrNull()
}

@Composable
fun ContainerOptions(
    continuation: Obj?,
    playback: DetailPlayback?,
    file: Obj?,
    audio: Int,
    sub: Int,
    pickAudio: (Int) -> Unit,
    pickSub: (Int) -> Unit,
    tabs: FocusRequester?,
    open: (Obj) -> Unit,
) {
    val title = playback?.item ?: continuation?.obj("item")
    val date = continuation?.upcomingEpisodeDate(androidx.compose.ui.platform.LocalConfiguration.current.locales[0])
    Column(Modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(7.dp)) {
        if (title?.str("kind") == "episode")
            Text(tr(R.string.next), fontSize = 18.sp, fontWeight = FontWeight.Bold)
        if (title != null) {
            var focused by remember { mutableStateOf(false) }
            val link =
                if (title.int("id") != null && title.str("remote") != "true")
                    Modifier.onFocusChanged { focused = it.isFocused }.clickable { open(title) }
                else Modifier
            Text(
                title.episodeTitle(
                    title.int("season_number")?.let { tr(R.string.card_season) + " " + it },
                    title.int("episode_number")?.let {
                        stringResource(R.string.card_episode_number, it.toString())
                    },
                ),
                link,
                fontSize = 14.sp,
                lineHeight = 19.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
                color = androidx.compose.ui.graphics.Color.White,
                textDecoration =
                    if (focused) androidx.compose.ui.text.style.TextDecoration.Underline else null,
            )
        }
        if (file != null) TrackButtons(file, audio, sub, pickAudio, pickSub, nextFocus = tabs)
        else if (date != null)
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                Symbol(Glyph.Calendar, Highlight, 17.dp)
                Text(stringResource(R.string.scheduled_air_date, date), color = Muted, fontSize = 14.sp)
            }
        else
            Text(
                tr(
                    when (continuation?.str("status")) {
                        "complete" -> R.string.all_seen
                        "unknown_order" -> R.string.unknown_order
                        "upcoming" -> R.string.upcoming
                        else -> R.string.unavailable
                    }
                ),
                color = Muted,
                fontSize = 14.sp,
            )
    }
}

@Composable
fun ContainerGrid(
    api: Api,
    parent: Int,
    collection: Boolean,
    revision: Int,
    tabs: FocusRequester?,
    initial: Boolean,
    open: (Obj) -> Unit,
) {
    var page by rememberSaveable { mutableIntStateOf(0) }
    var selected by rememberSaveable { mutableStateOf<Int?>(null) }
    var retry by remember { mutableIntStateOf(0) }
    var failed by remember { mutableStateOf(false) }
    var cards by remember { mutableStateOf<List<Obj>?>(null) }
    var pageChanged by remember { mutableStateOf(false) }
    LaunchedEffect(parent, page, revision, retry, api.catalogueRevision) {
        failed = false
        val filter = if (collection) "collection_id=$parent" else "parent_id=$parent&kind=episode"
        try {
            val rows = api.rows("items?$filter&skip=${page*48}&limit=49")
            if (rows.isEmpty() && page > 0) page-- else cards = rows
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
        }
    }
    if (failed) {
        CatalogueButton(tr(R.string.retry), Modifier.padding(start = 34.dp)) { retry++ }
        return
    }
    val rows = cards
    if (rows != null && rows.isEmpty()) {
        Text(tr(R.string.empty), Modifier.padding(start = 34.dp), color = Muted)
        return
    }
    val reported by
        produceState(emptySet<Int>(), parent, revision, api.catalogueRevision) {
            if (!collection)
                try {
                    value =
                        api.get("items/$parent/issues")
                            .list("issues")
                            .mapNotNull { it.int("item_id") }
                            .toSet()
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    value = emptySet()
                }
        }
    val phone = if (collection) phonePosters() else null
    val columns = when {
        collection -> gridColumns()
        mobile() -> columnsForWidth(windowWidthDp(), true)
        else -> 4
    }
    val context = if (collection) PosterContext.Collection else PosterContext.Season
    val inset = if (phone != null) PhonePosters.inset else if (portraitDetail()) 13.dp else 29.dp
    Column(Modifier.padding(horizontal = inset), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        val spacing = Arrangement.spacedBy(if (phone != null) PhonePosters.gap else 9.dp)
        if (rows == null) {
            repeat(2) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = spacing) {
                    repeat(columns) { PosterSkeleton(Modifier.weight(1f), context = context) }
                }
            }
            return@Column
        }
        val focusId =
            selected?.takeIf { id -> rows.take(48).any { it.int("id") == id } }
                ?: rows.first().int("id")
        rows.take(48).chunked(columns).forEachIndexed { index, row ->
            Row(Modifier.fillMaxWidth(), horizontalArrangement = spacing) {
                row.forEach { card ->
                    key(card.int("id")) {
                        var mod: Modifier = Modifier.fillMaxWidth()
                        if (index == 0 && tabs != null) mod = mod.focusProperties { up = tabs }
                        if ((initial || pageChanged) && card.int("id") == focusId)
                            mod = mod.initialFocus(page)
                        Box(Modifier.weight(1f)) {
                            Poster(
                                api,
                                card,
                                mod,
                                context = context,
                            ) {
                                selected = it.int("id")
                                open(it)
                            }
                            if (card.int("id") in reported)
                                Text(
                                    "⚠",
                                    Modifier.align(Alignment.TopEnd)
                                        .background(Night, Corners)
                                        .padding(5.dp),
                                    color = androidx.compose.ui.graphics.Color.Yellow,
                                )
                        }
                    }
                }
                repeat(columns - row.size) { Spacer(Modifier.weight(1f)) }
            }
        }
        fun change(delta: Int) {
            selected = null
            cards = null
            pageChanged = true
            page += delta
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            if (page > 0) CatalogueButton(tr(R.string.previous_page)) { change(-1) }
            if (rows.size > 48) CatalogueButton(tr(R.string.next_page)) { change(1) }
        }
    }
}
