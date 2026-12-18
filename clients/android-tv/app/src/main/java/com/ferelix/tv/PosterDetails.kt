package com.ferelix.tv

import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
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

private class PosterResources(
    val logo: androidx.compose.ui.graphics.painter.Painter,
    locale: Locale,
) {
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
    val resources = remember(logo, locale) { PosterResources(logo, locale) }
    CompositionLocalProvider(LocalPosterResources provides resources, content = content)
}

// Match ItemCard.vue and CardDetails.vue, including wrapped metadata on narrow cards.
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PosterDetails(item: Obj, context: PosterContext) {
    val kind = item.str("kind").ifBlank { item.str("item_kind") }
    val episode = kind == "episode"
    val inSeason = episode && context == PosterContext.Season
    val locale = androidx.compose.ui.platform.LocalConfiguration.current.locales[0]
    val score = item.num("tmdb_score")
    val resume = context == PosterContext.Resume
    val runtime =
        if (resume) {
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
    val gap = 12.dp
    // Collection and search cards include the type and regularly wrap to two lines.
    val line = with(androidx.compose.ui.platform.LocalDensity.current) { 16.sp.toDp() }
    val space = if (context == PosterContext.Collection) line * 2 + 4.dp else line
    FlowRow(
        Modifier.fillMaxWidth().padding(top = 4.dp).heightIn(min = space).clipToBounds(),
        horizontalArrangement = Arrangement.spacedBy(gap),
        verticalArrangement = Arrangement.spacedBy(4.dp),
        itemVerticalAlignment = Alignment.CenterVertically,
    ) {
        for (value in listOf(type, label, runtime)) {
            if (value.isNotBlank())
                Text(
                    value,
                    Modifier.detailSeparator(gap),
                    color = Muted,
                    fontSize = 12.sp,
                    lineHeight = 16.sp,
                )
        }
        if (!resume && !inSeason && score > 0) {
            Row(
                Modifier.detailSeparator(gap),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                val resources =
                    LocalPosterResources.current
                        ?: PosterResources(painterResource(R.drawable.tmdb_compact), locale)
                Image(resources.logo, "TMDB", Modifier.size(22.dp, 10.dp))
                Text(
                    resources.percent.format(score / 10),
                    color = Muted,
                    fontSize = 12.sp,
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
