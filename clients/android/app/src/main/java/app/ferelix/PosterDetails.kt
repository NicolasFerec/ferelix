package app.ferelix

import android.graphics.Paint
import android.graphics.Typeface
import android.text.TextPaint
import android.text.TextUtils
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.draw.drawWithCache
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.TransformOrigin
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.layout.layout
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.constrainWidth
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.text.NumberFormat
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale

internal fun releaseDate(value: String, locale: Locale): String {
    if (value.isBlank()) return ""
    return runCatching {
            LocalDate.parse(value)
                .format(DateTimeFormatter.ofLocalizedDate(FormatStyle.MEDIUM).withLocale(locale))
        }
        .getOrDefault(value)
}

@Composable
internal fun runtimeLabel(seconds: Double): String {
    val minutes = (seconds / 60).toInt()
    return when {
        seconds <= 0 -> ""
        minutes < 60 -> stringResource(R.string.minutes, minutes)
        else -> stringResource(R.string.hours_minutes, minutes / 60, minutes % 60)
    }
}

internal fun remainingMinutes(item: Obj): Int {
    val seconds =
        item.str("remaining_seconds").toDoubleOrNull()
            ?: (item.num("duration_seconds") - item.num("position_seconds"))
    return kotlin.math.ceil(seconds / 60).toInt().coerceAtLeast(0)
}

enum class PosterContext {
    Catalogue,
    Resume,
    Season,
    Collection,
}

private class CaptionPaints(density: androidx.compose.ui.unit.Density) {
    val heading =
        TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
            typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
            textSize = with(density) { PosterTitleSize.toPx() }
            color = android.graphics.Color.WHITE
        }
    val meta =
        Paint(Paint.ANTI_ALIAS_FLAG).apply {
            textSize = with(density) { 11.sp.toPx() }
            color = Muted.toArgb()
        }
}

private class PosterResources(
    val logo: androidx.compose.ui.graphics.painter.Painter,
    locale: Locale,
    density: androidx.compose.ui.unit.Density,
) {
    val paints = CaptionPaints(density)
    val percent =
        NumberFormat.getPercentInstance(locale).apply {
            roundingMode = java.math.RoundingMode.HALF_UP
        }
}

private val LocalPosterResources = staticCompositionLocalOf<PosterResources?> { null }

@Composable
internal fun SharedPosterResources(content: @Composable () -> Unit) {
    val locale = androidx.compose.ui.platform.LocalConfiguration.current.locales[0]
    val logo = painterResource(R.drawable.tmdb_compact)
    val density = androidx.compose.ui.platform.LocalDensity.current
    val resources = remember(logo, locale, density) { PosterResources(logo, locale, density) }
    CompositionLocalProvider(LocalPosterResources provides resources, content = content)
}

// Keep the line box fixed even on narrow TV cards. Fit only when the localized
// labels and score actually exceed the available width.
private fun Modifier.fitMetadata() = layout { measurable, constraints ->
    val line = measurable.measure(constraints.copy(minWidth = 0, maxWidth = Constraints.Infinity))
    val width = constraints.constrainWidth(line.width)
    val scale = minOf(1f, width.toFloat() / line.width.coerceAtLeast(1))
    layout(width, line.height) {
        if (scale == 1f) line.placeRelative(0, 0)
        else
            line.placeWithLayer(0, 0) {
                transformOrigin = TransformOrigin(0f, .5f)
                scaleX = scale
                scaleY = scale
            }
    }
}

@Composable
internal fun PosterDetails(item: Obj, context: PosterContext, gridTitle: String? = null) {
    val kind = item.str("kind").ifBlank { item.str("item_kind") }
    val episode = kind == "episode"
    val inSeason = episode && context == PosterContext.Season
    val locale = androidx.compose.ui.platform.LocalConfiguration.current.locales[0]
    val score = item.num("tmdb_score")
    val resume = context == PosterContext.Resume
    val runtime =
        if (resume && episode && item.str("resume_active") != "true") {
            tr(R.string.next)
        } else if (resume) {
            val minutes = remainingMinutes(item)
            if (minutes > 0)
                androidx.compose.ui.res.pluralStringResource(
                    R.plurals.minutes_left,
                    minutes,
                    minutes,
                )
            else ""
        } else
            runtimeLabel(
                if ("duration_seconds" in item) item.num("duration_seconds")
                else item.num("duration")
            )
    val label =
        if (episode) {
            val number = item.int("episode_number")?.toString() ?: "?"
            val season = item.int("season_number")
            if (inSeason || season == null) stringResource(R.string.card_episode_number, number)
            else stringResource(R.string.card_season_episode, season, number)
        } else item.str("year")
    val type =
        if (context == PosterContext.Collection || label.isBlank()) {
            when (kind) {
                "movie" -> tr(R.string.card_movie)
                "series" -> tr(R.string.card_series)
                "season" -> tr(R.string.card_season)
                "collection" -> tr(R.string.card_collection)
                else -> ""
            }
        } else ""
    val showScore = !resume && !inSeason && score > 0
    if (gridTitle != null) {
        val resources =
            LocalPosterResources.current
                ?: PosterResources(
                    painterResource(R.drawable.tmdb_compact),
                    locale,
                    androidx.compose.ui.platform.LocalDensity.current,
                )
        GridCaption(
            gridTitle,
            listOf(type, label, runtime).filter { it.isNotBlank() }.joinToString(" · "),
            if (showScore) resources.percent.format(score / 10) else "",
            resources,
        )
        return
    }
    val gap = 9.dp
    val line = with(androidx.compose.ui.platform.LocalDensity.current) { 16.sp.toDp() }
    Row(
        Modifier.fillMaxWidth().height(line).clipToBounds().fitMetadata(),
        horizontalArrangement = Arrangement.spacedBy(gap),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        for (value in listOf(type, label, runtime)) {
            if (value.isNotBlank())
                Text(
                    value,
                    Modifier.detailSeparator(gap),
                    color = Muted,
                    fontSize = 11.sp,
                    maxLines = 1,
                    lineHeight = 16.sp,
                )
        }
        if (showScore) {
            Row(
                Modifier.detailSeparator(gap),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                val resources =
                    LocalPosterResources.current
                        ?: PosterResources(
                            painterResource(R.drawable.tmdb_compact),
                            locale,
                            androidx.compose.ui.platform.LocalDensity.current,
                        )
                Image(resources.logo, "TMDB", Modifier.size(20.dp, 9.dp))
                Text(
                    resources.percent.format(score / 10),
                    color = Muted,
                    fontSize = 11.sp,
                    maxLines = 1,
                    lineHeight = 16.sp,
                )
            }
        }
    }
    if (inSeason || (episode && !resume && item.str("release_date").isNotBlank()))
        Text(
            releaseDate(item.str("release_date"), locale),
            Modifier.padding(top = 4.dp),
            color = Muted,
            fontSize = 12.sp,
            lineHeight = 16.sp,
        )
}

// A grid brings six captions into view at once. Cache each single-line layout
// instead of measuring a separate Material Text node for every field.
@Composable
private fun GridCaption(title: String, details: String, score: String, resources: PosterResources) {
    val density = androidx.compose.ui.platform.LocalDensity.current
    val height = with(density) { PosterTitleLine.toDp() + 16.sp.toDp() }
    val prefix = if (score.isNotEmpty() && details.isNotEmpty()) "$details · " else details
    Spacer(
        Modifier.fillMaxWidth()
            .padding(top = CaptionGap)
            .height(height)
            .semantics {
                contentDescription =
                    listOf(title, details, if (score.isEmpty()) "" else "TMDB $score")
                        .filter { it.isNotEmpty() }
                        .joinToString(", ")
            }
            .drawWithCache {
                val heading = resources.paints.heading
                val meta = resources.paints.meta
                val text =
                    TextUtils.ellipsize(title, heading, size.width, TextUtils.TruncateAt.END)
                        .toString()
                val baseline = PosterTitleLine.toPx() / 2 - (heading.ascent() + heading.descent()) / 2
                val center = size.height - 8.sp.toPx()
                val y = center - (meta.ascent() + meta.descent()) / 2
                val x = meta.measureText(prefix)
                val logo = Size(20.dp.toPx(), 9.dp.toPx())
                val scoreX = x + logo.width + 3.dp.toPx()
                val width = if (score.isEmpty()) x else scoreX + meta.measureText(score)
                val fit = minOf(1f, size.width / width.coerceAtLeast(1f))
                onDrawBehind {
                    drawContext.canvas.nativeCanvas.drawText(text, 0f, baseline, heading)
                    withTransform({ scale(fit, fit, Offset(0f, center)) }) {
                        drawContext.canvas.nativeCanvas.drawText(prefix, 0f, y, meta)
                        if (score.isNotEmpty()) {
                            drawContext.canvas.nativeCanvas.drawText(score, scoreX, y, meta)
                            withTransform({ translate(x, center - logo.height / 2) }) {
                                with(resources.logo) { draw(logo) }
                            }
                        }
                    }
                }
            }
    )
}
