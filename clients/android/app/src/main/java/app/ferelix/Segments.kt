package app.ferelix

import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.io.IOException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.jsonObject

data class SkipRange(val start: Long, val end: Long, val intro: Boolean, val automatic: Boolean)

internal fun skipRanges(response: Obj): List<SkipRange> =
    response.list("MediaSegments").mapNotNull { item ->
        val kind = item.str("kind")
        val mode = response.obj("SkipPreferences")?.str(kind)
        val start = item.str("start_ms").toLongOrNull() ?: return@mapNotNull null
        val end = item.str("end_ms").toLongOrNull() ?: return@mapNotNull null
        if (kind !in listOf("intro", "credits") || mode == "off" || start < 0 || start >= end)
            return@mapNotNull null
        SkipRange(start, end, kind == "intro", mode == "auto" && item.str("automatic") == "true")
    }

internal class SkipAction(val label: Int, val activate: () -> Unit)

@Composable
internal fun rememberSkip(session: Playback, hidden: Boolean): SkipAction? {
    val consumed = remember(session) { mutableSetOf<Long>() }
    var undo by remember(session) { mutableStateOf<Long?>(null) }
    val position = session.position
    val current = session.segments.firstOrNull { position in it.start until it.end }
    val blocked = hidden || session.ended || session.waiting || session.failure.isNotEmpty()
    val previous = remember(session) { longArrayOf(position) }
    SideEffect {
        if (current != null && position < previous[0] - 500) consumed.add(current.start)
        previous[0] = position
    }
    fun skip(segment: SkipRange, automatic: Boolean = false) {
        val target = if (automatic) minOf(segment.end, session.duration - 5500) else segment.end
        if (target <= session.position) return
        consumed.add(segment.start)
        undo = session.position
        session.seekTo(target)
    }
    LaunchedEffect(undo, blocked) {
        if (undo != null && !blocked) {
            delay(5000)
            undo = null
        }
    }
    LaunchedEffect(current, blocked, session.paused, undo) {
        if (!blocked && !session.paused && undo == null && current?.automatic == true &&
            current.start !in consumed) skip(current, automatic = true)
    }
    if (blocked) return null
    val target = undo
    if (target != null) return SkipAction(R.string.segment_undo) {
        undo = null
        session.seekTo(target)
    }
    if (current == null) return null
    return SkipAction(if (current.intro) R.string.segment_skipintro else R.string.segment_skipcredits) {
        skip(current)
    }
}

@Composable
internal fun SkipSettings(api: Api) {
    var values by remember(api) { mutableStateOf<Obj?>(null) }
    var busy by remember(api) { mutableStateOf(false) }
    var error by remember(api) { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    suspend fun request(body: Obj? = null) {
        if (busy) return
        busy = true
        error = false
        try {
            values = api.call("profile/skipping", body, if (body == null) "GET" else "PUT").jsonObject
        } catch (_: IOException) {
            error = true
        } catch (_: IllegalArgumentException) {
            error = true
        } finally {
            busy = false
        }
    }
    LaunchedEffect(api) { request() }
    if (error) Preference(tr(R.string.segment_failure)) { scope.launch { request() } }
    val prefs = values ?: return
    val modes = listOf("ask", "auto", "off")
    val labels =
        listOf(tr(R.string.segment_ask), tr(R.string.segment_auto), tr(R.string.segment_off))
    for ((key, label) in
        listOf("intro" to R.string.segment_intro, "credits" to R.string.segment_credits)) {
        val index = modes.indexOf(prefs.str(key)).coerceAtLeast(0)
        PreferenceChoice(tr(label), labels, index) { choice ->
            scope.launch { request(Obj(prefs + json(key to modes[choice]))) }
        }
    }
    Text(
        tr(R.string.segment_safety),
        Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
        color = Muted,
        fontSize = 13.sp,
        lineHeight = 17.sp,
    )
}
