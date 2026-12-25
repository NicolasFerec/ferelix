package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.*
import androidx.compose.ui.state.ToggleableState
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import androidx.compose.ui.window.Dialog

@Composable
fun Settings(api: Api, prefs: Options, close: () -> Unit) {
    var revision by remember { mutableIntStateOf(0) }
    val choices =
        mapOf(
            "subs" to
                (tr(R.string.subtitles) to
                    listOf(tr(R.string.auto), tr(R.string.simple), tr(R.string.burn))),
            "delay" to (tr(R.string.delay_label) to delays.map { "$it ms" }),
            "size" to (tr(R.string.size) to listOf("100%", "125%", "150%", "75%")),
        )
    Dialog(onDismissRequest = close) {
        Column(
            Modifier.width(460.dp)
                .background(Night, Corners)
                .border(1.dp, Color.White.copy(.14f), Corners)
                .padding(20.dp)
        ) {
            Text(tr(R.string.settings), fontSize = 20.sp, fontWeight = FontWeight.Bold)
            Spacer(Modifier.height(12.dp))
            Column(Modifier.weight(1f, fill = false).verticalScroll(rememberScrollState())) {
                for ((key, choice) in choices) {
                    val (label, values) = choice
                    val n = remember(revision) { prefs.choice(key) }
                    Preference(
                        label,
                        if (key == "subs") Modifier.initialFocus() else Modifier,
                        value = values[n],
                    ) {
                        prefs.set(key, (n + 1) % values.size)
                        revision++
                    }
                }
                SkipSettings(api)
                AutoLogin(prefs)
                val matchFrameRate = remember(revision) { prefs.enabled("frame") }
                Preference(tr(R.string.frame), enabled = matchFrameRate) {
                    prefs.set("frame", !matchFrameRate)
                    revision++
                }
            }
            Spacer(Modifier.height(16.dp))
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
            .onFocusChanged { focused = it.isFocused }
            .semantics {
                if (enabled != null) {
                    role = Role.Switch
                    toggleableState = ToggleableState(enabled)
                }
            }
            .clickable(onClick = change)
            .drawBehind {
                drawLine(
                    if (focused) Highlight else Color.White.copy(.09f),
                    Offset(0f, size.height),
                    Offset(size.width, size.height),
                    if (focused) 2.dp.toPx() else 1.dp.toPx(),
                )
            }
            .padding(vertical = 9.dp, horizontal = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Text(
            label,
            Modifier.weight(1f),
            fontSize = 14.sp,
            lineHeight = 18.sp,
            color = if (focused) Highlight else Color.White,
        )
        if (value != null) Text(value, fontSize = 13.sp, color = Muted)
        if (enabled != null)
            Box(
                Modifier.size(26.dp, 14.dp)
                    .background(if (enabled) Blue else Panel, CircleShape)
                    .padding(2.dp)
            ) {
                Box(
                    Modifier.align(if (enabled) Alignment.CenterEnd else Alignment.CenterStart)
                        .size(10.dp)
                        .background(if (enabled) Color.White else Muted, CircleShape)
                )
            }
    }
}
