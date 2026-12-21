package app.ferelix

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil3.compose.AsyncImage

@Composable
internal fun NextEpisodeScreen(
    episode: Obj,
    series: String,
    artwork: String?,
    seconds: Int?,
    onPlay: () -> Unit,
    onBack: () -> Unit,
) {
    BoxWithConstraints(Modifier.fillMaxSize().background(Night)) {
        val portrait = maxHeight > maxWidth
        val compact = maxHeight < 400.dp
        val shade = Color(0xff080d17)
        if (artwork != null)
            AsyncImage(artwork, null, Modifier.matchParentSize(), contentScale = ContentScale.Crop)
        val gradient =
            if (portrait)
                Brush.verticalGradient(0f to shade.copy(.15f), .55f to shade.copy(.9f), 1f to shade)
            else
                Brush.horizontalGradient(
                    0f to shade,
                    .42f to shade.copy(.82f),
                    .68f to shade.copy(.32f),
                    1f to shade.copy(.06f),
                )
        Box(Modifier.matchParentSize().background(gradient))
        Column(
            Modifier.fillMaxSize()
                .safeDrawingPadding()
                .verticalScroll(rememberScrollState())
                .padding(
                    horizontal = maxWidth * .07f,
                    vertical = if (portrait) maxHeight * .09f else 16.dp,
                ),
            verticalArrangement = if (portrait) Arrangement.Bottom else Arrangement.Center,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.width(30.dp).height(2.dp).background(Color(0xff3886ff)))
                Spacer(Modifier.width(10.dp))
                Text(
                    tr(R.string.play_next).uppercase(),
                    color = Color(0xffbfdbfe),
                    fontWeight = FontWeight.Bold,
                    fontSize = 12.sp,
                    letterSpacing = 1.8.sp,
                )
            }
            Spacer(Modifier.height(if (compact) 10.dp else 20.dp))
            val details =
                listOfNotNull(
                        series.takeIf { it.isNotBlank() },
                        episode.int("season_number")?.let { tr(R.string.card_season) + " $it" },
                        episode.int("episode_number")?.let {
                            stringResource(R.string.card_episode_number, it.toString())
                        },
                    )
                    .joinToString(" · ")
            if (details.isNotBlank())
                Text(
                    details,
                    color = Color(0xffe5e7eb),
                    fontSize = 15.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            val size = if (compact) 26 else if (portrait) 32 else 42
            Text(
                episode.str("title"),
                Modifier.fillMaxWidth(if (portrait) 1f else .78f),
                color = Color.White,
                fontWeight = FontWeight.Bold,
                fontSize = size.sp,
                lineHeight = (size + 6).sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            Spacer(Modifier.height(if (compact) 14.dp else 24.dp))
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                CatalogueButton(
                    tr(R.string.play_now),
                    Modifier.initialFocus(),
                    icon = Glyph.Play,
                    primary = true,
                    onClick = onPlay,
                )
                CatalogueButton(tr(R.string.back), onClick = onBack)
            }
            if (seconds != null) {
                Spacer(Modifier.height(if (compact) 10.dp else 16.dp))
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    CircularProgressIndicator(
                        progress = { seconds / 10f },
                        modifier = Modifier.size(18.dp),
                        color = Color(0xff60a5fa),
                        trackColor = Color.White.copy(.25f),
                        strokeWidth = 2.dp,
                    )
                    Text(
                        stringResource(R.string.next_countdown, seconds),
                        color = Color(0xffe5e7eb),
                        fontSize = 14.sp,
                    )
                }
            }
        }
    }
}
