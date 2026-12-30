package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties

@Composable
fun Settings(api: Api, prefs: Options, close: () -> Unit) {
    var revision by remember { mutableIntStateOf(0) }
    var playback by remember { mutableStateOf(false) }
    Dialog(
        onDismissRequest = { if (playback) playback = false else close() },
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Column(
            Modifier.padding(12.dp)
                .widthIn(max = 780.dp)
                .fillMaxWidth()
                .background(Night, Corners)
                .border(1.dp, Color.White.copy(.14f), Corners)
                .padding(if (mobile()) 14.dp else 20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            if (playback) {
                PlaybackSettings(api) { playback = false }
                return@Column
            }
            Text(
                tr(R.string.settings),
                color = Color.White,
                fontSize = 21.sp,
                fontWeight = FontWeight.Bold,
            )
            Column(
                Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                CatalogueButton(
                    tr(R.string.playback_settings), Modifier.initialFocus(), icon = Glyph.Play
                ) { playback = true }
                AdaptivePair(
                    first = {
                        SettingsSection(R.string.subtitles, Glyph.SubtitleTrack) {
                            val choices =
                                mapOf(
                                    "subs" to
                                        (R.string.subtitle_mode to
                                            listOf(
                                                tr(R.string.auto),
                                                tr(R.string.simple),
                                                tr(R.string.burn),
                                            )),
                                    "delay" to (R.string.delay_label to delays.map { "$it ms" }),
                                    "size" to
                                        (R.string.size to listOf("100%", "125%", "150%", "75%")),
                                )
                            for ((key, choice) in choices) {
                                val (label, values) = choice
                                val index = remember(revision) { prefs.choice(key) }
                                PreferenceChoice(tr(label), values, index) {
                                    prefs.set(key, it)
                                    revision++
                                }
                            }
                        }
                    },
                    second = {
                        SettingsSection(R.string.segment_settings, Glyph.Forward) {
                            SkipSettings(api)
                        }
                    },
                )
                SettingsSection(R.string.this_device, Glyph.Settings) {
                    PrivacyButton()
                    AdaptivePair(
                        first = { AutoLogin(prefs) },
                        second = {
                            val matchFrameRate = remember(revision) { prefs.enabled("frame") }
                            Preference(tr(R.string.frame), enabled = matchFrameRate) {
                                prefs.set("frame", !matchFrameRate)
                                revision++
                            }
                        },
                    )
                }
            }
            CatalogueButton(
                tr(R.string.close_settings),
                Modifier.align(Alignment.End),
                primary = true,
                onClick = close,
            )
        }
    }
}

@Composable
private fun AdaptivePair(first: @Composable () -> Unit, second: @Composable () -> Unit) {
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        if (maxWidth >= 660.dp) {
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Box(Modifier.weight(1f)) { first() }
                Box(Modifier.weight(1f)) { second() }
            }
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                first()
                second()
            }
        }
    }
}

@Composable
private fun SettingsSection(title: Int, icon: Glyph, content: @Composable () -> Unit) {
    Column(
        Modifier.fillMaxWidth().background(Panel, Corners).padding(10.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Row(
            Modifier.padding(horizontal = 8.dp, vertical = 6.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Symbol(icon, Highlight)
            Text(tr(title), color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
        }
        content()
    }
}

@Composable
internal fun PreferenceChoice(
    label: String,
    values: List<String>,
    selected: Int,
    initial: Boolean = false,
    choose: (Int) -> Unit,
) {
    var expanded by remember { mutableStateOf(false) }
    Box {
        Preference(label, if (initial) Modifier.initialFocus() else Modifier, values[selected]) {
            expanded = true
        }
        DropdownMenu(
            expanded = expanded,
            onDismissRequest = { expanded = false },
            containerColor = Panel,
        ) {
            values.forEachIndexed { index, value ->
                var focused by remember { mutableStateOf(false) }
                val current = index == selected
                DropdownMenuItem(
                    text = { Text(value, color = Color.White) },
                    modifier =
                        (if (current) Modifier.initialFocus() else Modifier)
                            .onFocusChanged { focused = it.isFocused }
                            .background(if (focused) Blue else Color.Transparent)
                            .semantics { this.selected = current },
                    trailingIcon = {
                        if (current) Symbol(Glyph.Check, if (focused) Color.White else Highlight)
                    },
                    onClick = {
                        expanded = false
                        if (!current) choose(index)
                    },
                )
            }
        }
    }
}

@Composable
internal fun Preference(
    label: String,
    modifier: Modifier = Modifier,
    value: String? = null,
    enabled: Boolean? = null,
    change: () -> Unit,
) {
    var focused by remember { mutableStateOf(false) }
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = if (mobile()) 48.dp else 42.dp)
            .clip(Corners)
            .background(if (focused) Blue else Night.copy(.75f))
            .onFocusChanged { focused = it.isFocused }
            .semantics {
                if (enabled != null) {
                    role = Role.Switch
                    toggleableState = ToggleableState(enabled)
                }
            }
            .clickable(onClick = change)
            .padding(vertical = 8.dp, horizontal = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(
            label,
            Modifier.weight(1f),
            fontSize = 14.sp,
            lineHeight = 18.sp,
            color = Color.White,
        )
        if (value != null) {
            val tint = if (focused) Color.White else Muted
            Text(
                value,
                Modifier.widthIn(max = 145.dp),
                fontSize = 13.sp,
                lineHeight = 17.sp,
                color = tint,
            )
            Symbol(Glyph.Down, tint, 14.dp)
        }
        if (enabled != null)
            Box(
                Modifier.size(32.dp, 18.dp)
                    .background(if (enabled) Blue else Muted.copy(.3f), Corners)
                    .padding(2.dp)
            ) {
                Box(
                    Modifier.align(if (enabled) Alignment.CenterEnd else Alignment.CenterStart)
                        .size(14.dp)
                        .background(if (enabled) Color.White else Muted, CircleShape)
                )
            }
    }
}
