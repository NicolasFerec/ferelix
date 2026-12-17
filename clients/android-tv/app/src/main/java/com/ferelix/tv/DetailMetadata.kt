package com.ferelix.tv

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.*
import androidx.compose.ui.text.font.*
import androidx.compose.ui.text.style.*
import androidx.compose.ui.unit.*
import coil3.compose.AsyncImage
import kotlin.math.roundToInt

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

data class Actor(val name: String, val roles: String, val portrait: String)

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
                    .orEmpty(),
            )
        }

@Composable
fun CastRow(api: Api, cast: List<Actor>) {
    Text(
        tr(R.string.cast),
        Modifier.padding(start = 34.dp),
        fontWeight = FontWeight.SemiBold,
        fontSize = 20.sp,
    )
    LazyRow(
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
                    .focusable()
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
                    AsyncImage(
                        api.image(person.portrait),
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

@Composable
fun DetailHeading(d: Obj, file: Obj?, isFile: Boolean, rate: (Int) -> Unit) {
    val directors = remember(d) { d.directors() }
    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
        if (d.int("episode_number") != null)
            Text(
                "S${d.int("season_number")?:"?"} · E${d.int("episode_number")}",
                fontSize = 12.sp,
                letterSpacing = 1.sp,
                color = Muted,
            )
        Text(
            d.str("title").ifBlank { d.str("file_name") },
            fontSize = 29.sp,
            lineHeight = 32.sp,
            fontWeight = FontWeight.Bold,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
        )
        if (directors.isNotEmpty())
            Text(
                stringResource(
                    R.string.director,
                    android.icu.text.ListFormatter.getInstance().format(directors),
                ),
                fontSize = 14.sp,
                color = Muted,
            )
    }
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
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
            val minutes =
                ((if (isFile) file?.num("duration") ?: 0.0 else d.num("duration_seconds")) / 60)
                    .roundToInt()
            val runtime =
                when {
                    minutes >= 60 ->
                        stringResource(R.string.hours_minutes, minutes / 60, minutes % 60)
                    minutes > 0 -> stringResource(R.string.minutes, minutes)
                    else -> ""
                }
            val date =
                if (d.str("kind") == "episode" && d.str("release_date").isNotEmpty())
                    runCatching {
                            java.time.LocalDate.parse(d.str("release_date"))
                                .format(
                                    java.time.format.DateTimeFormatter.ofLocalizedDate(
                                        java.time.format.FormatStyle.MEDIUM
                                    )
                                )
                        }
                        .getOrDefault(d.str("year"))
                else d.str("year")
            Text(
                listOf(date, runtime, d.list("genres").joinToString(", ") { it.str("name") })
                    .filter { it.isNotBlank() }
                    .joinToString("   ·   "),
                color = Muted,
                fontSize = 14.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            if (d.num("tmdb_score") > 0) {
                Image(
                    painterResource(R.drawable.tmdb_compact),
                    "TMDB",
                    Modifier.width(34.dp).height(15.dp),
                )
                Text(
                    "${(d.num("tmdb_score")*10).roundToInt()} %",
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                if (!isFile && d.str("kind") != "collection") Text(" · ", color = Muted)
            }
            if (!isFile && d.str("kind") != "collection")
                Stars(d.num("my_rating").roundToInt(), rate)
        }
    }
}

@Composable
fun Synopsis(text: String, compact: Boolean = false) {
    var expanded by remember { mutableStateOf(false) }
    var long by remember(text) { mutableStateOf(false) }
    var focused by remember { mutableStateOf(false) }
    val toggle =
        if (compact && long)
            Modifier.onFocusChanged { focused = it.isFocused }
                .clickable(
                    onClickLabel = tr(if (expanded) R.string.show_less else R.string.show_more)
                ) {
                    expanded = !expanded
                }
        else Modifier
    Column {
        Text(
            text,
            modifier = toggle,
            color = if (focused) Highlight else Color(0xffd7dce5),
            fontSize = 14.sp,
            lineHeight = 20.sp,
            maxLines = if (expanded) Int.MAX_VALUE else if (compact) 2 else 3,
            overflow = TextOverflow.Ellipsis,
            onTextLayout = { if (!expanded) long = it.hasVisualOverflow },
        )
        if (long && !compact)
            CatalogueButton(
                tr(if (expanded) R.string.show_less else R.string.show_more),
                tab = true,
            ) {
                expanded = !expanded
            }
    }
}

fun Obj.episodeTitle() =
    listOfNotNull(
            int("season_number")?.let { "S$it" },
            int("episode_number")?.let { "E$it" },
            str("title"),
        )
        .joinToString(" · ")

fun Obj.videoLabel() =
    listOfNotNull(
            if (int("width") != null && int("height") != null) "${int("width")} × ${int("height")}"
            else null,
            str("codec").uppercase(),
            str("profile"),
            when {
                int("dv_profile") != null -> "Dolby Vision"
                str("hdr10_plus") == "true" -> "HDR10+"
                str("color_transfer") == "smpte2084" -> "HDR10"
                str("color_transfer") == "arib-std-b67" -> "HLG"
                else -> null
            },
            str("fps").toDoubleOrNull()?.let { "%.3f fps".format(it) },
        )
        .filter { it.isNotBlank() }
        .joinToString(" · ")

@Composable
fun TrackLine(icon: Glyph, title: String, field: @Composable () -> Unit) {
    Row(
        Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Symbol(icon, Muted, 16.dp)
        Text(title, Modifier.width(82.dp), fontSize = 13.sp, color = Muted)
        Box(Modifier.weight(1f)) { field() }
    }
}

@Composable
fun TrackField(label: String, modifier: Modifier = Modifier, open: (() -> Unit)? = null) {
    var focused by remember { mutableStateOf(false) }
    Row(
        modifier
            .fillMaxWidth()
            .heightIn(min = 32.dp)
            .clip(Corners)
            .background(if (focused) Panel else Night.copy(.78f))
            .border(
                if (focused) 2.dp else 1.dp,
                if (focused) Highlight else Color.White.copy(.14f),
                Corners,
            )
            .onFocusChanged { focused = it.isFocused }
            .then(if (open != null) Modifier.clickable(onClick = open) else Modifier)
            .padding(horizontal = 10.dp, vertical = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            label,
            Modifier.weight(1f),
            fontSize = 13.sp,
            lineHeight = 16.sp,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
        )
        if (open != null) Symbol(Glyph.Down, Muted, 16.dp)
    }
}
