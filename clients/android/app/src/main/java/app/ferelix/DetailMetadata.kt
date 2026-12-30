package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.*
import androidx.compose.ui.text.style.*
import androidx.compose.ui.unit.*
import coil3.compose.AsyncImage
import kotlin.math.roundToInt

// TMDB genre names can be composite or come from a different metadata locale.
@Composable
internal fun Obj.primaryGenre(): String {
    val genre = list("genres").firstOrNull() ?: return ""
    val name = genre.str("name").substringBefore(" & ").trim()
    return when (genre.int("id")) {
        10765, 878 -> tr(R.string.science_fiction)
        10759, 28 -> tr(R.string.action_genre)
        12 -> tr(R.string.adventure_genre)
        14 -> tr(R.string.fantasy_genre)
        80 -> tr(R.string.crime_genre)
        18 -> tr(R.string.drama_genre)
        35 -> tr(R.string.comedy_genre)
        10751 -> tr(R.string.family_genre)
        27 -> tr(R.string.horror_genre)
        36 -> tr(R.string.history_genre)
        9648 -> tr(R.string.mystery_genre)
        10768, 10752 -> tr(R.string.war_genre)
        10762 -> tr(R.string.kids_genre)
        99 -> tr(R.string.documentary_genre)
        10402 -> tr(R.string.music_genre)
        10764 -> tr(R.string.reality_genre)
        else -> if (name.equals("Sci-Fi", ignoreCase = true)) tr(R.string.science_fiction) else name
    }
}

fun Obj.directors() =
    list("credits")
        .filter {
            it.str("group") != "cast" &&
                it.str("department") != "Acting" &&
                it.str("job").ifBlank { it.str("role") } == "Director"
        }
        .map { it.str("name").trim() }
        .filter { it.isNotBlank() }
        .distinct()

data class Actor(
    val name: String,
    val roles: String,
    val portrait: String,
    val personId: Int? = null,
)

fun Obj.cast() =
    list("credits")
        .filter {
            val group = it.str("group")
            val department = it.str("department")
            it.str("name").isNotBlank() &&
                (if (group.isNotEmpty()) group == "cast"
                else
                    department == "Acting" ||
                        (department.isEmpty() &&
                            it.str("source") != "anidb" &&
                            it.str("job").isBlank()))
        }
        .groupBy {
            if (it.str("id").isBlank()) it.str("name") else it.str("source") + ":" + it.str("id")
        }
        .values
        .map { credits ->
            Actor(
                credits.first().str("name"),
                credits
                    .map {
                        it.str("role").ifBlank { it.str("character") }.ifBlank { it.str("job") }
                    }
                    .filter { it.isNotBlank() }
                    .distinct()
                    .joinToString(" · "),
                credits
                    .firstNotNullOfOrNull {
                        it.str("portrait_url").takeIf { path -> path.startsWith("/api/v1/items/") }
                    }
                    .orEmpty()
                    .ifEmpty { credits.first().str("portrait") },
                credits.first().personId(),
            )
        }

@Composable
fun CastRow(
    api: Api,
    cast: List<Actor>,
    open: (Obj) -> Unit,
    label: String = tr(R.string.cast),
    deferPortraits: Boolean = false,
) {
    Text(
        label,
        Modifier.padding(start = 34.dp),
        fontWeight = FontWeight.SemiBold,
        fontSize = 20.sp,
    )
    CatalogueRow(
        Modifier.fillMaxWidth().focusGroup(),
        horizontalArrangement = Arrangement.spacedBy(9.dp),
        contentPadding = PaddingValues(horizontal = 32.dp, vertical = 10.dp),
    ) {
        items(cast) { person ->
            var focus by remember { mutableStateOf(false) }
            Column(
                Modifier.width(116.dp)
                    .onFocusChanged { focus = it.isFocused }
                    .border(2.dp, if (focus) Highlight else Color.Transparent, Corners)
                    .then(
                        if (person.personId != null)
                            Modifier.clickable { open(personCard(person.personId)) }
                        else Modifier
                    )
                    .padding(5.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Box(
                    Modifier.width(96.dp)
                        .height(144.dp)
                        .clip(Corners)
                        .background(Color.White.copy(.06f)),
                    contentAlignment = Alignment.Center,
                ) {
                    Symbol(Glyph.Person, Color.White.copy(.24f), 55.dp)
                    if (!deferPortraits) AsyncImage(
                        api.art(person.portrait),
                        null,
                        Modifier.fillMaxSize(),
                        contentScale = ContentScale.Crop,
                    )
                }
                Text(
                    person.name,
                    Modifier.padding(top = 6.dp),
                    fontSize = 13.sp,
                    lineHeight = 16.sp,
                    maxLines = 2,
                    fontWeight = FontWeight.SemiBold,
                    textAlign = TextAlign.Center,
                    overflow = TextOverflow.Ellipsis,
                )
                if (person.roles.isNotBlank())
                    Text(
                        person.roles,
                        color = Muted,
                        fontSize = 12.sp,
                        lineHeight = 15.sp,
                        maxLines = 2,
                        textAlign = TextAlign.Center,
                        overflow = TextOverflow.Ellipsis,
                    )
            }
        }
    }
}

// Match CardDetails.vue. The row clips the leading dot on each wrapped line.
private val detailGap = 16.dp

internal fun Modifier.detailSeparator(gap: Dp = detailGap) = drawBehind {
    val distance = gap.toPx() / 2
    val x = if (layoutDirection == LayoutDirection.Ltr) -distance else size.width + distance
    drawCircle(Muted, 1.dp.toPx(), Offset(x, size.height / 2))
}

@Composable
internal fun DetailTagline(text: String) {
    Text(text, fontSize = 15.sp, fontStyle = FontStyle.Italic, color = Color(0xffd1d5db))
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DetailHeading(d: Obj, file: Obj?, isFile: Boolean, rate: (Int) -> Unit, open: (Obj) -> Unit) {
    val compact = portraitDetail()
    val directors = remember(d) { d.directors() }
    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
        val episode = d.str("kind") == "episode"
        val series = if (episode) d.obj("series_preview")?.str("title").orEmpty() else ""
        val title = d.str("title").ifBlank { d.str("file_name") }
        val id = if (episode) d.int("series_id") else null
        fun openSeries() = open(json("item_id" to id, "selected_season" to d.int("parent_id")))
        if (id != null && series.isNotBlank()) {
            var focused by remember { mutableStateOf(false) }
            Row(
                Modifier.heightIn(min = if (mobile()) 48.dp else 36.dp)
                    .onFocusChanged { focused = it.isFocused }
                    .border(1.dp, if (focused) Highlight else Color.Transparent, Corners)
                    .clickable { openSeries() },
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text(
                    series,
                    Modifier.weight(1f, fill = false),
                    color = if (focused) Highlight else Color.White,
                    fontSize = if (compact) 23.sp else 29.sp,
                    lineHeight = if (compact) 26.sp else 32.sp,
                    fontWeight = FontWeight.Bold,
                )
                Symbol(Glyph.Right, Highlight, 22.dp)
            }
        } else {
            Text(
                series.ifBlank { title },
                fontSize = if (compact) 23.sp else 29.sp,
                lineHeight = if (compact) 26.sp else 32.sp,
                fontWeight = FontWeight.Bold,
            )
        }
        if (episode) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                val season = d.int("season_number")?.let { tr(R.string.card_season) + " " + it }
                val link = id != null && (season != null || series.isBlank())
                if (link) TextLink(season ?: tr(R.string.series_link), ::openSeries)
                else if (season != null) Text(season, color = Muted)
                Text(
                    (if (link || season != null) " · " else "") +
                        stringResource(
                            R.string.card_episode_number,
                            d.str("episode_number").ifBlank { "?" },
                        ),
                    color = Muted,
                    fontSize = 14.sp,
                )
            }
            if (series.isNotBlank()) Text(title, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
        }
        if (directors.isNotEmpty())
            FlowRow(itemVerticalAlignment = Alignment.CenterVertically) {
                Text(stringResource(R.string.director, ""), color = Muted, fontSize = 14.sp)
                directors.forEachIndexed { index, name ->
                    if (index > 0) Text(", ", color = Muted)
                    val id =
                        d.list("credits")
                            .firstOrNull {
                                it.str("name").trim() == name &&
                                    it.str("job").ifBlank { it.str("role") } == "Director"
                            }
                            ?.personId()
                    if (id != null) TextLink(name) { open(personCard(id)) }
                    else Text(name, color = Muted, fontSize = 14.sp)
                }
            }
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        FlowRow(
            modifier = Modifier.clipToBounds(),
            horizontalArrangement = Arrangement.spacedBy(detailGap),
            verticalArrangement = Arrangement.spacedBy(4.dp),
            itemVerticalAlignment = Alignment.CenterVertically,
        ) {
            val age = d.str("age_rating")
            if (age.isNotBlank())
                Text(
                    age,
                    Modifier.background(Color.Black.copy(.5f), Corners)
                        .border(1.dp, Color.White.copy(.23f), Corners)
                        .padding(horizontal = 6.dp, vertical = 2.dp),
                    fontSize = 12.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            val runtime =
                runtimeLabel(
                    if (isFile) file?.num("duration") ?: 0.0 else d.num("duration_seconds")
                )
            val date =
                if (d.str("kind") == "episode" && d.str("release_date").isNotEmpty())
                    releaseDate(
                        d.str("release_date"),
                        androidx.compose.ui.platform.LocalConfiguration.current.locales[0],
                    )
                else d.str("year")
            for (value in
                listOf(date, runtime, if (mobile()) d.list("genres").joinToString(", ") { it.str("name") } else d.primaryGenre())) {
                if (value.isNotBlank())
                    Text(
                        value,
                        Modifier.detailSeparator(),
                        color = Muted,
                        fontSize = 14.sp,
                        maxLines = if (compact) 3 else 2,
                        overflow = TextOverflow.Ellipsis,
                    )
            }
        }
        val ratingGap = if (compact) 10.dp else 16.dp
        FlowRow(
            modifier = Modifier.clipToBounds(),
            itemVerticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(ratingGap),
        ) {
            if (d.num("tmdb_score") > 0) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                ) {
                    Image(
                        painterResource(R.drawable.tmdb_compact),
                        "TMDB",
                        Modifier.width(34.dp).height(15.dp),
                    )
                    Text(
                        "${(d.num("tmdb_score") * 10).roundToInt()} %",
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
            if (!isFile && d.str("remote") != "true" && d.str("kind") != "collection")
                Box(Modifier.detailSeparator(ratingGap)) {
                    Stars(d.num("my_rating").roundToInt(), rate)
                }
        }
    }
}

private val numberedEpisode = Regex("""[ée]pisode\s*(\d+)""", RegexOption.IGNORE_CASE)

fun Obj.episodeTitle(season: String?, episode: String?): String {
    val title = str("title").trim()
    val number = numberedEpisode.matchEntire(title)?.groupValues?.get(1)?.toIntOrNull()
    val repeated = number != null && number == int("episode_number")
    return listOfNotNull(season, episode, title.takeUnless { repeated || it.isBlank() })
        .joinToString(" · ")
}

@Composable
fun TrackLine(icon: Glyph, title: String, field: @Composable () -> Unit) {
    Row(
        Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(
            Modifier.width(96.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Symbol(icon, Color(0xff9ca3af), 16.dp)
            Text(title, fontSize = 13.sp, color = Color(0xff9ca3af))
        }
        Box(Modifier.weight(1f)) { field() }
    }
}

@Composable
fun TrackField(
    label: String,
    modifier: Modifier = Modifier,
    flag: String? = null,
    expanded: Boolean = false,
    open: (() -> Unit)? = null,
    technologies: List<String> = emptyList(),
    afterLanguage: Boolean = false,
) {
    var focused by remember { mutableStateOf(false) }
    val hot = focused || expanded
    val labelColor = if (hot) Color.White else Color(0xffd1d5db)
    Row(
        modifier
            .clip(Corners)
            .border(1.dp, if (hot) Color(0xff3b82f6) else Color.Transparent, Corners)
            .onFocusChanged { focused = it.isFocused }
            .then(
                if (open != null)
                    Modifier.clickable(interactionSource = null, indication = null, onClick = open)
                else Modifier
            )
            .padding(horizontal = 6.dp, vertical = 3.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (flag != null) rememberFlagSheet().Flag(flag)
        TrackLabel(label, technologies, afterLanguage, 13.sp, labelColor, lineHeight = 20.sp)
        if (open != null) {
            Spacer(Modifier.width(4.dp))
            Symbol(if (expanded) Glyph.Up else Glyph.Down, Muted, 14.dp)
        }
    }
}
