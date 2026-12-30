package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.Dialog
import java.text.Collator
import java.util.Locale
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

internal data class PlaybackPreferences(
    val audio: String,
    val subtitles: String,
    val mode: String,
    val sdh: Boolean,
    val autoplay: Boolean,
) {
    // Omit unchanged values so editing audio cannot overwrite another client's autoplay change.
    fun changes(previous: PlaybackPreferences) = buildJsonObject {
        if (audio != previous.audio) put("preferred_audio_language", audio.ifBlank { null })
        if (subtitles != previous.subtitles) put("preferred_subtitle_language", subtitles.ifBlank { null })
        if (mode != previous.mode) put("subtitle_mode", mode)
        if (sdh != previous.sdh) put("prefer_sdh", sdh)
        if (autoplay != previous.autoplay) put("autoplay_next_episode", autoplay)
    }
}

internal fun Obj.playbackPreferences() =
    PlaybackPreferences(
        str("preferred_audio_language"),
        str("preferred_subtitle_language"),
        str("subtitle_mode").also { require(it in listOf("off", "forced", "always")) },
        str("prefer_sdh").toBooleanStrict(),
        str("autoplay_next_episode").toBooleanStrict(),
    )

internal suspend fun Api.playbackPreferences(changes: Obj? = null): PlaybackPreferences {
    val result = call("users/me/playback", changes, if (changes == null) "GET" else "PATCH")
        .jsonObject.playbackPreferences()
    autoplay = result.autoplay
    return result
}

private val regions = listOf("fr-fr", "fr-ca", "en-us", "en-gb", "es-es", "es-mx", "pt-br", "pt-pt", "zh-cn", "zh-tw")

internal fun playbackLanguages(locale: Locale, subtitles: Boolean, current: String): List<String> {
    val collator = Collator.getInstance(locale)
    val codes = Locale.getISOLanguages().toMutableSet()
    if (subtitles) codes.addAll(regions)
    if (current.isNotBlank()) codes.add(current)
    return listOf("") + codes.sortedWith(compareBy(collator) { Locale.forLanguageTag(it).getDisplayName(locale) })
}

@Composable
private fun LanguagePreference(label: String, current: String, subtitles: Boolean, choose: (String) -> Unit) {
    val locale = LocalConfiguration.current.locales[0]
    val fallback = tr(R.string.default_track)
    fun name(code: String): String =
        if (code.isBlank()) fallback else Locale.forLanguageTag(code).getDisplayName(locale).ifBlank { code }
    var expanded by remember { mutableStateOf(false) }
    Preference(label, if (!subtitles) Modifier.initialFocus() else Modifier, name(current)) {
        expanded = true
    }
    if (!expanded) return
    Dialog(onDismissRequest = { expanded = false }) {
        Column(Modifier.widthIn(max = 420.dp).background(Night, Corners).padding(14.dp)) {
            Text(label, fontWeight = FontWeight.Bold, modifier = Modifier.padding(8.dp))
            val codes = remember(locale, subtitles, current) { playbackLanguages(locale, subtitles, current) }
            val index = codes.indexOf(current).coerceAtLeast(0)
            var focusInitial by remember { mutableStateOf(true) }
            LazyColumn(Modifier.heightIn(max = 340.dp), state = rememberLazyListState(index)) {
                items(codes, key = { it }) { code ->
                    val selectedCode = code == current
                    var focused by remember { mutableStateOf(false) }
                    val focus = if (selectedCode && focusInitial) Modifier.initialFocus() else Modifier
                    Row(
                        focus.fillMaxWidth().heightIn(min = 48.dp)
                            .onFocusChanged {
                                focused = it.isFocused
                                if (focused) focusInitial = false
                            }
                            .background(if (focused) Blue else Color.Transparent, Corners)
                            .semantics { selected = selectedCode }
                            .clickable {
                                expanded = false
                                choose(code)
                            }
                            .padding(10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(name(code), Modifier.weight(1f), color = Color.White)
                        if (selectedCode) Symbol(Glyph.Check, Color.White)
                    }
                }
            }
        }
    }
}

@Composable
internal fun ColumnScope.PlaybackSettings(api: Api, back: () -> Unit) {
    var original by remember(api) { mutableStateOf<PlaybackPreferences?>(null) }
    var draft by remember(api) { mutableStateOf<PlaybackPreferences?>(null) }
    var busy by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    suspend fun request(changes: Obj? = null) {
        if (busy) return
        busy = true
        failed = false
        try {
            val result = api.playbackPreferences(changes)
            original = result
            draft = result
            if (changes != null) back()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
        } finally {
            busy = false
        }
    }
    LaunchedEffect(api) { request() }
    val value = draft
    Text(tr(R.string.playback_settings), color = Color.White, fontWeight = FontWeight.Bold, fontSize = 21.sp)
    Text(tr(R.string.playback_shared), color = Muted, fontSize = 14.sp)
    if (value != null) {
        Column(
            Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()).fillMaxWidth()
                .background(Panel, Corners).padding(10.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            LanguagePreference(tr(R.string.preferred_audio), value.audio, false) {
                draft = value.copy(audio = it)
            }
            val modes = listOf("off", "forced", "always")
            PreferenceChoice(
                tr(R.string.subtitles),
                listOf(tr(R.string.off), tr(R.string.forced_only), tr(R.string.always_available)),
                modes.indexOf(value.mode),
            ) { draft = value.copy(mode = modes[it]) }
            if (value.mode != "off") {
                LanguagePreference(tr(R.string.preferred_subtitles), value.subtitles, true) {
                    draft = value.copy(subtitles = it)
                }
                Preference(tr(R.string.prefer_sdh), enabled = value.sdh) {
                    draft = value.copy(sdh = !value.sdh)
                }
            }
            Preference(tr(R.string.autoplay_next), enabled = value.autoplay) {
                draft = value.copy(autoplay = !value.autoplay)
            }
        }
    }
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (failed) Text(tr(if (value == null) R.string.error else R.string.retry_message), color = Color.White)
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp, Alignment.End)) {
        CatalogueButton(tr(R.string.cancel), onClick = back)
        if (value == null && failed)
            CatalogueButton(tr(R.string.retry), Modifier.initialFocus(), primary = true) {
                scope.launch { request() }
            }
        if (value != null) CatalogueButton(tr(R.string.save_changes), primary = true) {
            val changes = value.changes(requireNotNull(original))
            if (!busy && changes.isEmpty()) back()
            else scope.launch { request(changes) }
        }
    }
}
