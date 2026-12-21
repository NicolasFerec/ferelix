package app.ferelix

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlin.math.roundToLong
import kotlinx.coroutines.delay

// Each press has a new identity, including repeats in the same direction.
internal class TransportFeedback(val icon: Glyph, val distanceMs: Long = 0)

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
            Modifier.sizeIn(minWidth = 64.dp, minHeight = 64.dp)
                .background(Color.Black.copy(.7f), CircleShape)
                .testTag("feedback-${feedback.icon}"),
            contentAlignment = Alignment.Center,
        ) {
            Column(
                Modifier.padding(horizontal = 10.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Symbol(feedback.icon, Color.White, if (feedback.distanceMs == 0L) 32.dp else 24.dp)
                if (feedback.distanceMs != 0L) {
                    Text(
                        stringResource(
                            R.string.seek_distance,
                            (feedback.distanceMs / 1000.0).roundToLong(),
                        ),
                        color = Color.White,
                        fontSize = 13.sp,
                    )
                }
            }
        }
    }
}

@Composable
internal fun NextEpisodeButton(play: () -> Unit) {
    Action(tr(R.string.play_next), icon = Glyph.Next, iconOnly = true, click = play)
}
