package app.ferelix

import android.view.KeyEvent
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Popup
import androidx.compose.ui.window.PopupProperties
import kotlin.math.roundToInt

@Composable
internal fun GammaMenu(gamma: PlayerGamma, onMenuHeight: (Int) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box {
        Action(tr(R.string.picture), icon = Glyph.Picture, iconOnly = true) { open = true }
        if (open) Popup(
            popupPositionProvider = ControlMenuPosition,
            onDismissRequest = { open = false },
            properties = PopupProperties(focusable = true),
        ) {
            DisposableEffect(Unit) { onDispose { onMenuHeight(0) } }
            Column(
                Modifier.width(276.dp).onSizeChanged { onMenuHeight(it.height) }
                    .background(Color(0xfa101827), Corners)
                    .border(1.dp, Color.White.copy(.14f), Corners).padding(14.dp),
            ) {
                if (gamma.failed) Text(tr(R.string.gamma_failed), color = Color.White)
                else GammaControls(gamma.profile, gamma.steps, gamma::adjust)
            }
        }
    }
}

@Composable
internal fun GammaControls(profile: GammaProfile, steps: Int, adjust: (Int) -> Unit) {
    val focus = remember { FocusRequester() }
    var focused by remember { mutableStateOf(false) }
    val label = tr(R.string.gamma)
    val value = "%.2f".format(gammaExponent(steps))
    LaunchedEffect(Unit) {
        withFrameNanos {}
        focus.requestFocus()
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(label, color = Color.White, fontSize = 16.sp)
        Text(value, color = Highlight, fontSize = 16.sp)
    }
    Text(tr(profile.label), color = Muted, fontSize = 13.sp)
    Slider(
        value = steps.toFloat(),
        onValueChange = { adjust(it.roundToInt()) },
        valueRange = -30f..30f,
        colors = SliderDefaults.colors(thumbColor = Highlight, activeTrackColor = Highlight),
        modifier = Modifier.fillMaxWidth().focusRequester(focus).onFocusChanged { focused = it.isFocused }
            .border(1.dp, if (focused) Highlight else Color.Transparent, Corners)
            .semantics { contentDescription = label; stateDescription = value }
            .onPreviewKeyEvent {
                val event = it.nativeKeyEvent
                val delta = when (event.keyCode) {
                    KeyEvent.KEYCODE_DPAD_LEFT -> -1
                    KeyEvent.KEYCODE_DPAD_RIGHT -> 1
                    else -> return@onPreviewKeyEvent false
                }
                if (event.action == KeyEvent.ACTION_DOWN) adjust((steps + delta).coerceIn(-30, 30))
                true
            },
    )
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(tr(R.string.gamma_darker), color = Muted, fontSize = 12.sp)
        Text(tr(R.string.gamma_lighter), color = Muted, fontSize = 12.sp)
    }
    Action(tr(R.string.gamma_reset)) { adjust(0) }
}
