package com.ferelix.tv

import android.content.ClipData
import android.content.ClipboardManager
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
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
        Modifier.fillMaxSize().padding(28.dp),
        horizontalArrangement = Arrangement.spacedBy(24.dp),
    ) {
        LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            item { Text(tr(R.string.settings), fontSize = 24.sp) }
            item {
                Action(
                    tr(R.string.logout) + " · " + api.server,
                    Modifier.initialFocus(),
                    click = logout,
                )
            }
            item {
                Action(tr(R.string.reset)) {
                    prefs.prefs.edit().clear().apply()
                    revision++
                }
            }
            items(choices.keys.toList()) { k ->
                val (label, values) = choices.getValue(k)
                val n = remember(revision) { prefs.choice(k) }
                Action("$label  ·  ${values[n]}", Modifier.fillMaxWidth()) {
                    prefs.set(k, (n + 1) % values.size)
                    revision++
                }
            }
            items(switches.keys.toList()) { key ->
                val on = remember(revision) { prefs.enabled(key) }
                Action((if (on) "✓   " else "○   ") + switches[key], Modifier.fillMaxWidth(), on) {
                    prefs.set(key, !on)
                    revision++
                }
            }
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(tr(R.string.report), fontSize = 21.sp)
            Action(tr(if (copied) R.string.copied else R.string.copy)) {
                api.context
                    .getSystemService(ClipboardManager::class.java)
                    .setPrimaryClip(ClipData.newPlainText("Ferelix", report))
                copied = true
            }
            LazyColumn(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                items(report.lines()) { line ->
                    Text(
                        line,
                        Modifier.fillMaxWidth().background(Panel).padding(5.dp).focusable(),
                        fontSize = 13.sp,
                        lineHeight = 17.sp,
                        color = Muted,
                    )
                }
            }
        }
    }
}
