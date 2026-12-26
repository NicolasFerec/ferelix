package app.ferelix

import android.view.KeyEvent
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.key.onPreviewKeyEvent

// A dialog or a newly focused player button can receive the rest of a press
// that started elsewhere. Only forward releases for presses we passed through.
@Composable
internal fun Modifier.remoteConfirm(onPress: () -> Boolean = { false }): Modifier {
    val forwarded = remember { mutableSetOf<Int>() }
    return onPreviewKeyEvent { key ->
        val event = key.nativeKeyEvent
        val code = event.keyCode
        if (code != KeyEvent.KEYCODE_DPAD_CENTER && code != KeyEvent.KEYCODE_ENTER &&
            code != KeyEvent.KEYCODE_NUMPAD_ENTER && code != KeyEvent.KEYCODE_BUTTON_A
        ) return@onPreviewKeyEvent false

        when (event.action) {
            KeyEvent.ACTION_DOWN -> {
                if (event.repeatCount > 0) return@onPreviewKeyEvent true
                val consumed = onPress()
                if (consumed) forwarded.remove(code) else forwarded.add(code)
                consumed
            }
            KeyEvent.ACTION_UP -> !forwarded.remove(code)
            else -> false
        }
    }
}

@Composable
internal fun Modifier.playerConfirm(
    active: Boolean,
    controlsVisible: Boolean,
    timeline: Boolean,
    showControls: () -> Unit,
    toggle: () -> Unit,
    skip: (() -> Unit)? = null,
): Modifier = remoteConfirm {
    when {
        !active -> false
        timeline -> {
            showControls()
            true
        }
        !controlsVisible && skip != null -> {
            skip()
            true
        }
        !controlsVisible -> {
            toggle()
            showControls()
            true
        }
        else -> false
    }
}
