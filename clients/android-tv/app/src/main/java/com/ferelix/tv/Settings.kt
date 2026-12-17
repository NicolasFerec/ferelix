package com.ferelix.tv

import android.content.ClipData
import android.content.ClipboardManager
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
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
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*

@Composable
fun Settings(api: Api, prefs: Options, logout: () -> Unit) {
    var revision by remember { mutableIntStateOf(0) }
    var copied by remember { mutableStateOf(false) }
    val report = remember { Capabilities(api.context, prefs).report() }
    val choices =
        mapOf(
            "rate" to
                (tr(R.string.rate) to
                    listOf(tr(R.string.auto), "10 Mbps", "20 Mbps", "40 Mbps", "80 Mbps")),
            "subs" to
                (tr(R.string.subtitles) to
                    listOf(tr(R.string.auto), tr(R.string.simple), tr(R.string.burn))),
            "delay" to (tr(R.string.delay_label) to delays.map { "$it ms" }),
            "size" to (tr(R.string.size) to listOf("100%", "125%", "150%", "75%")),
        )
    val switches =
        mapOf("frame" to tr(R.string.frame), "software" to tr(R.string.software)) +
            (videoTypes.keys + audioTypes.keys + hdrTypes.keys).associateWith { it.uppercase() } +
            bitstreams.keys.associate {
                "pass:$it" to tr(R.string.passthrough) + " · " + it.uppercase()
            }
    Row(
        Modifier.fillMaxSize().padding(horizontal = 36.dp, vertical = 24.dp),
        horizontalArrangement = Arrangement.spacedBy(36.dp),
    ) {
        Column(Modifier.weight(1f)) {
            Text(tr(R.string.settings), fontSize = 24.sp, fontWeight = FontWeight.Bold)
            Text(
                api.server,
                color = Muted,
                fontSize = 13.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(16.dp))
            LazyColumn(Modifier.weight(1f)) {
                itemsIndexed(choices.keys.toList()) { index, k ->
                    val (label, values) = choices.getValue(k)
                    val n = remember(revision) { prefs.choice(k) }
                    Preference(
                        label,
                        if (index == 0) Modifier.initialFocus() else Modifier,
                        value = values[n],
                    ) {
                        prefs.set(k, (n + 1) % values.size)
                        revision++
                    }
                }
                items(switches.keys.toList()) { key ->
                    val on = remember(revision) { prefs.enabled(key) }
                    Preference(switches.getValue(key), enabled = on) {
                        prefs.set(key, !on)
                        revision++
                    }
                }
                item {
                    Action(tr(R.string.reset), icon = Glyph.Restart) {
                        prefs.prefs.edit().clear().apply()
                        revision++
                    }
                }
            }
            Action(tr(R.string.logout), icon = Glyph.Close, click = logout)
        }
        Box(Modifier.width(1.dp).fillMaxHeight().background(Color.White.copy(.1f)))
        Column(Modifier.weight(1f)) {
            Text(tr(R.string.report), fontSize = 21.sp, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(6.dp))
            LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                items(report.lines().filter { it.isNotBlank() }) { line ->
                    var focused by remember { mutableStateOf(false) }
                    Column(
                        Modifier.fillMaxWidth()
                            .onFocusChanged { focused = it.isFocused }
                            .focusable()
                            .background(if (focused) Panel else Color.Transparent, Corners)
                            .padding(8.dp)
                    ) {
                        val parts = line.split(" · ", limit = 3)
                        Text(
                            parts.take(2).joinToString("   ·   "),
                            fontSize = 13.sp,
                            lineHeight = 18.sp,
                            color = if (focused) Highlight else Color.White,
                            fontWeight = FontWeight.Medium,
                        )
                        parts.getOrNull(2)?.let {
                            Text(it, fontSize = 12.sp, lineHeight = 16.sp, color = Muted)
                        }
                    }
                }
            }
            Action(tr(if (copied) R.string.copied else R.string.copy)) {
                api.context
                    .getSystemService(ClipboardManager::class.java)
                    .setPrimaryClip(ClipData.newPlainText("Ferelix", report))
                copied = true
            }
        }
    }
}

@Composable
private fun Preference(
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
