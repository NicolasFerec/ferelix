package app.ferelix

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

// Each press has a new identity, including repeats in the same direction.
internal class TransportFeedback(val icon: Glyph)

@Composable
internal fun TransportIndicator(feedback: TransportFeedback?, clear: () -> Unit) {
    if (feedback == null) return
    LaunchedEffect(feedback) {
        delay(750)
        clear()
    }
    val alignment =
        when (feedback.icon) {
            Glyph.Rewind -> BiasAbsoluteAlignment(-.5f, 0f)
            Glyph.Forward -> BiasAbsoluteAlignment(.5f, 0f)
            else -> Alignment.Center
        }
    Box(Modifier.fillMaxSize(), contentAlignment = alignment) {
        Box(
            Modifier.size(64.dp)
                .background(Color.Black.copy(.7f), CircleShape)
                .testTag("feedback-${feedback.icon}"),
            contentAlignment = Alignment.Center,
        ) {
            Symbol(feedback.icon, Color.White, 32.dp)
        }
    }
}

@Composable
internal fun NextEpisodeButton(play: () -> Unit) {
    Action(tr(R.string.play_next), icon = Glyph.Next, iconOnly = true, click = play)
}
