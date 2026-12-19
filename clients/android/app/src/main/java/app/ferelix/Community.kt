package app.ferelix

import android.os.Build
import android.widget.Toast
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.Dialog
import androidx.lifecycle.*
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.text.DateFormat
import java.util.Date
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

internal fun singleVideoTrack(category: String, tracks: Obj?): Int? =
    if (category == "video") tracks?.keys?.singleOrNull()?.toInt() else null

private fun Obj.strings(key: String) =
    (get(key) as? JsonArray)?.map { it.jsonPrimitive.content }.orEmpty()

private fun dateLabel(value: Long) =
    DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT).format(Date(value))

@Composable
private fun term(key: String) =
    tr(
        when (key) {
            "audio" -> R.string.community_audio
            "video" -> R.string.community_video
            "subtitles" -> R.string.community_subtitles
            "playback" -> R.string.community_playback
            "content" -> R.string.community_content
            "metadata" -> R.string.community_metadata
            "other" -> R.string.community_other
            "silent" -> R.string.community_silent
            "delay" -> R.string.community_delay
            "language" -> R.string.community_language
            "noise" -> R.string.community_noise
            "volume" -> R.string.community_volume
            "missing" -> R.string.community_missing
            "black" -> R.string.community_black
            "artifacts" -> R.string.community_artifacts
            "quality" -> R.string.community_quality
            "colors" -> R.string.community_colors
            "stutter" -> R.string.community_stutter
            "crop" -> R.string.community_crop
            "translation" -> R.string.community_translation
            "encoding" -> R.string.community_encoding
            "failed" -> R.string.community_failed
            "loading" -> R.string.community_loading
            "stopped" -> R.string.community_stopped
            "transcode" -> R.string.community_transcode
            "movie" -> R.string.community_movie
            "episode" -> R.string.community_episode
            "incomplete" -> R.string.community_incomplete
            "edition" -> R.string.community_edition
            "title" -> R.string.community_title
            "poster" -> R.string.community_poster
            "summary" -> R.string.community_summary
            "order" -> R.string.community_order
            "mapping" -> R.string.community_mapping
            "open" -> R.string.community_open
            "working" -> R.string.community_working
            "obsolete" -> R.string.community_obsolete
            "resolved" -> R.string.community_resolved
            "closed" -> R.string.community_closed
            "info" -> R.string.community_info
            "urgent" -> R.string.community_urgent
            "maintenance" -> R.string.community_maintenance
            else -> R.string.community_other
        }
    )

@Composable
internal fun IssueButton(
    api: Api,
    item: Int,
    file: Int?,
    menu: Boolean,
    play: ((Int, Int, Long) -> Unit)?,
) {
    var show by remember(item) { mutableStateOf(false) }
    val count by
        produceState(0, item, show) {
            if (!show)
                try {
                    value = api.get("items/$item/issues").list("issues").size
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    value = 0
                }
        }
    CatalogueButton(
        if (count > 0) "⚠ " + tr(R.string.community_known) + " · $count"
        else tr(R.string.community_report),
        icon = Glyph.Report,
        iconOnly = !menu && count == 0,
        active = count > 0,
    ) {
        show = true
    }
    if (show) IssueSheet(api, item, file, play = play) { show = false }
}

@Composable
internal fun IssueSheet(
    api: Api,
    item: Int?,
    file: Int?,
    playback: Playback? = null,
    play: ((Int, Int, Long) -> Unit)? = null,
    close: () -> Unit,
) {
    var target by remember { mutableStateOf(item) }
    var page by remember { mutableStateOf<Obj?>(null) }
    var selected by remember { mutableStateOf<Obj?>(null) }
    var writing by remember { mutableStateOf(playback != null) }
    var failure by remember { mutableIntStateOf(0) }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val position = remember { playback?.position }
    val sessionId = remember { playback?.reportSession }
    var offset by remember { mutableIntStateOf(0) }
    var targets by remember { mutableStateOf(emptyList<Obj>()) }
    LaunchedEffect(target, offset) {
        failure = 0
        try {
            val data =
                if (target == null) json("issues" to JsonArray(api.rows("users/me/issues")))
                else api.get("items/$target/issues")
            page = data
            if (target != null && data.list("editions").isEmpty())
                targets = api.rows("items/$target/report-targets?skip=$offset")
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failure = R.string.community_failedrequest
        }
    }
    fun send(issue: Obj?, body: Obj, corrected: Boolean = false) {
        if (sending) return
        sending = true
        scope.launch {
            try {
                val path =
                    if (issue == null) "issues"
                    else "issues/" + issue.int("id") + if (corrected) "/verify" else "/confirm"
                api.call(
                    path,
                    if (issue == null) body
                    else Obj(body + ("generation" to issue.getValue("generation"))),
                )
                api.catalogueRevision++
                Toast.makeText(api.context, R.string.community_sent, Toast.LENGTH_SHORT).show()
                close()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                failure =
                    if ((e as? HttpFailure)?.status == 429) R.string.community_cooldown
                    else R.string.community_failedrequest
            } finally {
                sending = false
            }
        }
    }
    Dialog(onDismissRequest = close) {
        Column(
            Modifier.fillMaxWidth()
                .background(Night, Corners)
                .verticalScroll(rememberScrollState())
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    tr(if (item == null) R.string.community_mine else R.string.community_report),
                    Modifier.weight(1f),
                    fontSize = 19.sp,
                )
                CatalogueButton(
                    tr(R.string.community_close),
                    Modifier.initialFocus(),
                    onClick = close,
                )
            }
            if (failure != 0) Text(tr(failure), color = Color.Red)
            val data = page
            if (data == null) {
                if (failure == 0) CircularProgressIndicator()
                return@Column
            }
            val editions = data.list("editions")
            val issues = data.list("issues")
            if (!writing) {
                if (editions.isNotEmpty())
                    CatalogueButton(tr(R.string.community_report), primary = true) {
                        writing = true
                    }
                if (item == null && issues.isEmpty()) Text(tr(R.string.community_empty))
                for (i in issues) {
                    HorizontalDivider()
                    Text(i.str("title") + " · " + term(i.str("status")), color = Highlight)
                    Text(
                        term(i.str("category")) +
                            " · " +
                            term(i.str("reason")) +
                            " " +
                            i.str("label") +
                            " · #" +
                            i.str("file_id")
                    )
                    if (
                        play != null &&
                            i.str("position").isNotEmpty() &&
                            i.int("file_id") != null &&
                            i.int("item_id") != null
                    ) {
                        val at = (1000 * i.num("position")).toLong()
                        CatalogueButton(clock(at), icon = Glyph.Play) {
                            close()
                            play(i.int("item_id")!!, i.int("file_id")!!, at)
                        }
                    }
                    Text(tr(R.string.community_people) + " · " + i.str("count"), color = Muted)
                    i.strings("comments").forEach { Text(it) }
                    if (i.str("reply").isNotBlank())
                        Text(
                            tr(R.string.community_reply) + " · " + i.str("reply"),
                            color = Highlight,
                        )
                    val obsolete = i.str("status") == "obsolete"
                    if (obsolete)
                        Text(
                            tr(R.string.community_replaced) +
                                " " +
                                dateLabel(i.num("expires").toLong())
                        )
                    if (i.str("status") in listOf("open", "working", "obsolete")) {
                        CatalogueButton(
                            tr(
                                if (obsolete) R.string.community_persists
                                else R.string.community_confirm
                            )
                        ) {
                            selected = i
                            if (target != i.int("item_id")) page = null
                            target = i.int("item_id")
                            writing = true
                        }
                        if (obsolete)
                            CatalogueButton(tr(R.string.community_fixed)) {
                                send(
                                    i,
                                    json("file_id" to i.int("file_id"), "corrected" to true),
                                    true,
                                )
                            }
                    }
                }
                if (targets.isNotEmpty()) {
                    Text(tr(R.string.community_select))
                    for (t in targets.take(50)) CatalogueButton(t.str("title")) {
                        page = null
                        target = t.int("id")
                        writing = true
                    }
                    if (offset > 0) CatalogueButton("←") { offset -= 50 }
                    if (targets.size > 50) CatalogueButton("→") { offset += 50 }
                }
            } else if (editions.isNotEmpty()) {
                val issue = selected
                val initial = issue?.int("file_id") ?: file?.takeIf { item == target }
                var edition by remember { mutableStateOf(initial ?: editions.first().int("id")) }
                val options = data.obj("reasons") ?: return@Column
                val keys = options.keys.toList()
                var category by remember {
                    mutableStateOf(
                        issue?.str("category")
                            ?: if (playback?.failure.isNullOrEmpty()) "audio" else "playback"
                    )
                }
                val reasons = options.strings(category)
                var reason by
                    remember(category) { mutableStateOf(issue?.str("reason") ?: reasons.first()) }
                val tracks = editions.find { it.int("id") == edition }?.obj("tracks")?.obj(category)
                val onlyVideo = singleVideoTrack(category, tracks)
                var track by
                    remember(category, edition, tracks) {
                        val index =
                            when {
                                issue != null ->
                                    if (issue.str("status") == "obsolete") null
                                    else issue.int("track")
                                category == "audio" -> playback?.audio
                                category == "subtitles" -> playback?.sub
                                else -> null
                            }
                        mutableStateOf(
                            onlyVideo ?: index?.takeIf { tracks?.containsKey(it.toString()) == true } ?: -1
                        )
                    }
                var comment by remember { mutableStateOf("") }
                var include by remember { mutableStateOf(true) }
                if (issue == null) {
                    if (playback == null && editions.size > 1)
                        ChoiceMenu(
                            editions.find { it.int("id") == edition }?.str("label").orEmpty(),
                            null,
                            editions.map { it.int("id")!! to it.str("label") },
                            edition ?: -1,
                            Modifier.fillMaxWidth(),
                            field = true,
                        ) {
                            edition = it
                        }
                    ChoiceMenu(
                        term(category),
                        null,
                        keys.mapIndexed { n, k -> n to term(k) },
                        keys.indexOf(category),
                        Modifier.fillMaxWidth(),
                        field = true,
                    ) {
                        category = keys[it]
                    }
                    ChoiceMenu(
                        term(reason),
                        null,
                        reasons.mapIndexed { n, k -> n to term(k) },
                        reasons.indexOf(reason),
                        Modifier.fillMaxWidth(),
                        field = true,
                    ) {
                        reason = reasons[it]
                    }
                } else Text(issue.str("title") + " · " + term(reason))
                if (!tracks.isNullOrEmpty() && onlyVideo == null &&
                    (issue == null || issue.str("status") == "obsolete")
                ) {
                    val choices =
                        listOf(-1 to tr(R.string.community_none)) +
                            tracks.map { it.key.toInt() to it.value.jsonPrimitive.content }
                    ChoiceMenu(
                        tr(R.string.community_track) +
                            " · " +
                            choices.first { it.first == track }.second,
                        null,
                        choices,
                        track,
                        Modifier.fillMaxWidth(),
                        field = true,
                    ) {
                        track = it
                    }
                }
                if (position != null)
                    CatalogueButton(
                        (if (include) "✓ " else "") +
                            tr(R.string.community_position) +
                            " · " +
                            clock(position)
                    ) {
                        include = !include
                    }
                OutlinedTextField(
                    comment,
                    { comment = it.take(1500) },
                    Modifier.fillMaxWidth().remoteInput(),
                    label = { Text(tr(R.string.community_comment)) },
                )
                Text(tr(R.string.community_public), fontSize = 12.sp, color = Muted)
                val match = issues.find {
                    it.int("file_id") == edition &&
                        it.str("category") == category &&
                        it.str("reason") == reason &&
                        it.int("track") == track.takeIf { v -> v >= 0 }
                }
                val appVersion =
                    remember(api) {
                        api.context.packageManager
                            .getPackageInfo(api.context.packageName, 0)
                            .versionName
                    }
                val body =
                    json(
                        "item_id" to target,
                        "file_id" to edition,
                        "category" to category,
                        "reason" to reason,
                        "track" to track.takeIf { it >= 0 },
                        "comment" to comment,
                        "session_id" to sessionId,
                        "position" to position?.takeIf { include }?.div(1000.0),
                        "device" to
                            "${api.context.platformName} ${Build.VERSION.RELEASE} · ${Build.MODEL} · $appVersion",
                        "error" to playback?.failure?.take(500),
                        "distinct" to (match != null),
                    )
                if (issue == null && match != null) {
                    Text(
                        tr(R.string.community_duplicate) +
                            " " +
                            match.strings("comments").firstOrNull().orEmpty()
                    )
                    CatalogueButton(tr(R.string.community_same)) { send(match, body) }
                }
                if (issue != null || reason != "other" || comment.isNotBlank())
                    CatalogueButton(
                        tr(
                            if (issue == null && match != null) R.string.community_distinct
                            else R.string.community_send
                        ),
                        primary = true,
                    ) {
                        send(issue, body)
                    }
                if (failure != 0) Text(tr(failure), color = Color.Red)
            } else Text(tr(R.string.community_failedrequest))
        }
    }
}

internal fun reminderKey(n: Obj, now: Long): String? {
    if (
        n.str("reminder") != "true" ||
            now < n.num("starts") ||
            (n.num("expires") > 0 && now >= n.num("expires"))
    )
        return null
    val diff = n.num("maintenance").toLong() - now
    val step =
        if (n.str("maintenance").isBlank()) 0
        else if (diff <= 0) return null
        else listOf(2, 10, 30).firstOrNull { diff <= it * 60000 } ?: return null
    return "notice:${n.int("id")}:${n.int("revision")}:$step"
}

@Composable
internal fun TvNotices(api: Api, player: Boolean = false) {
    val owner = LocalLifecycleOwner.current
    val prefs =
        remember(api) { api.context.getSharedPreferences("announcements-" + api.sessionId, 0) }
    var rows by remember(api) { mutableStateOf(emptyList<Obj>()) }
    var banner by remember(api) { mutableStateOf<Obj?>(null) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(api, owner) {
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            while (isActive) {
                try {
                    rows = api.rows("announcements")
                    if (player)
                        for (n in rows) {
                            val key = reminderKey(n, System.currentTimeMillis()) ?: continue
                            if (!prefs.contains(key)) {
                                prefs.edit().putBoolean(key, true).apply()
                                try {
                                    banner = n
                                    delay(9000)
                                } finally {
                                    banner = null
                                }
                            }
                        }
                } catch (e: CancellationException) {
                    throw e
                } catch (_: Exception) {
                    rows = emptyList()
                }
                delay(30000)
            }
        }
    }
    var instant by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(rows) {
        while (rows.any { it.str("maintenance").isNotBlank() }) {
            instant = System.currentTimeMillis()
            delay(10000)
        }
    }
    val n = if (player) banner else rows.firstOrNull { it.str("seen") != "true" }
    if (n == null) return
    val maintenance = n.num("maintenance").toLong()
    var expanded by remember(n) { mutableStateOf(false) }
    val heading =
        term(n.str("kind")) +
            " · " +
            n.str("title") +
            if (maintenance > 0)
                " · " +
                    dateLabel(maintenance) +
                    " · " +
                    ((maintenance - instant + 59999) / 60000).coerceAtLeast(0) +
                    " " +
                    tr(R.string.community_minutes)
            else ""
    Row(
        Modifier.fillMaxWidth()
            .padding(24.dp, 6.dp)
            .background(Night.copy(alpha = .95f), Corners)
            .padding(10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(heading, color = Highlight, maxLines = 1)
            Text(n.str("message"), maxLines = if (player) 3 else 1)
        }
        if (!player) CatalogueButton(tr(R.string.community_announcements)) { expanded = true }
    }
    if (expanded)
        Dialog({ expanded = false }) {
            Column(
                Modifier.background(Night, Corners)
                    .verticalScroll(rememberScrollState())
                    .padding(18.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Text(heading, color = Highlight)
                Text(n.str("message"))
                CatalogueButton(
                    tr(
                        if (n.str("receipt") == "true") R.string.community_ack
                        else R.string.community_close
                    ),
                    Modifier.initialFocus(),
                ) {
                    scope.launch {
                        try {
                            api.call(
                                "announcements/${n.int("id")}/receipt?revision=${n.int("revision")}",
                                json(),
                                "PUT",
                            )
                            rows = rows - n
                            expanded = false
                        } catch (e: CancellationException) {
                            throw e
                        } catch (_: Exception) {
                            Toast.makeText(api.context, R.string.error, Toast.LENGTH_SHORT).show()
                        }
                    }
                }
            }
        }
}
