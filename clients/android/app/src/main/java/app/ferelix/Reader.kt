package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.*
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.*
import coil3.compose.AsyncImage
import java.net.URLEncoder
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

internal fun Obj.personId() = int("id")?.takeIf { it > 0 && str("source") == "tmdb" }

internal fun personCard(id: Int) = json("kind" to "person", "id" to id)

internal fun Obj.destination(): String =
    when {
        str("kind") == "person" -> "person/${int("id")}"
        int("remote_movie_id") != null -> "remote/movie/${int("remote_movie_id")}"
        str("remote") == "true" && str("kind") == "episode" ->
            "episode/${int("parent_id")}/${int("episode_number")}"
        int("item_id") != null -> "item/${int("item_id")}"
        int("tmdb_id") != null -> "remote/${str("kind")}/${int("tmdb_id")}"
        str("kind").isEmpty() -> "file/${int("id")}"
        else -> "item/${int("id")}"
    }

internal fun Api.art(path: String) =
    image(path)
        ?: path
            .takeIf { it.startsWith("https://image.tmdb.org/t/p/") }
            ?.replace("/t/p/w185/", "/t/p/w342/")

internal val Api.language: String
    get() {
        val locale = context.resources.configuration.locales[0]
        return (locale.language + if (locale.country.length == 2) "-" + locale.country else "")
            .takeIf { it.matches(Regex("[a-z]{2,3}(-[A-Z]{2})?")) } ?: "en"
    }

internal suspend fun Api.remoteTitle(kind: String, id: Int): Obj {
    val title = get("discovery/$kind/$id?language=$language")
    return Obj(title + json("id" to id, "remote" to true, "followed_tmdb_id" to id))
}

@Composable
internal fun TextLink(label: String, action: () -> Unit) {
    var focused by remember { mutableStateOf(false) }
    Text(
        label,
        Modifier.onFocusChanged { focused = it.isFocused }
            .border(1.dp, if (focused) Highlight else Color.Transparent, Corners)
            .clickable(onClick = action)
            .padding(4.dp),
        fontSize = 14.sp,
        color = if (focused) Color.White else Muted,
    )
}

internal fun Obj.workCard(group: String? = null): Obj? {
    val parts = str("key").split(":")
    if (parts.size != 3) return null
    val id = parts.last().toIntOrNull() ?: return null
    val local = int("item_id") ?: id.takeIf { parts.first() == "local" }
    val roles = group?.let { obj("credits")?.get(it) as? JsonArray }
    return Obj(
        this +
            json(
                "kind" to parts[1],
                "item_id" to local,
                "tmdb_id" to id.takeIf { local == null },
                "role_label" to roles?.joinToString(", ") { it.jsonPrimitive.content },
            )
    )
}

internal fun LazyGridScope.section(label: String, cards: List<Obj>, api: Api, open: (Obj) -> Unit) {
    if (cards.isEmpty()) return
    item(span = { GridItemSpan(maxLineSpan) }) {
        Text(label, Modifier.padding(top = 10.dp), fontSize = 19.sp, fontWeight = FontWeight.Bold)
    }
    items(cards, key = { label + it.destination() }) { card ->
        Column {
            Poster(api, card, context = PosterContext.Collection, open = open)
            if (card.str("role_label").isNotBlank())
                Text(card.str("role_label"), color = Muted, fontSize = 12.sp)
        }
    }
}

internal class Filmography(val person: Obj) {
    val available: List<Obj>
    val groups: List<List<Obj>>

    init {
        val works = person.list("works")
        available = run {
            val byId = works.associateBy { it.int("item_id") }
            person.list("available").map { card ->
                val w = byId[card.int("id")]
                val roles =
                    (w?.get("roles") as? JsonArray)?.joinToString(", ") { it.jsonPrimitive.content }
                Obj(card + json("role_label" to roles))
            }
        }
        groups = run {
            val cards = available.associateBy { it.int("id") }
            listOf("cast", "crew").map { group ->
                works
                    .filter {
                        it.str("available_only") != "true" &&
                            it.obj("credits")?.containsKey(group) == true
                    }
                    .mapNotNull { it.workCard(group) }
                    .map { work ->
                        cards[work.int("item_id")]?.let {
                            Obj(work + it + json("role_label" to work.str("role_label")))
                        } ?: work
                    }
                    .distinctBy { it.destination() }
            }
        }
    }
}

internal val readerInset @Composable get() = if (phonePosters() != null) PhonePosters.inset else 32.dp
internal val readerColumns @Composable get() =
    Arrangement.spacedBy(if (phonePosters() != null) PhonePosters.gap else 10.dp)
internal val personRows = Arrangement.spacedBy(12.dp)
internal val personPadding @Composable get() = PaddingValues(readerInset, 16.dp)

@Composable
internal fun PersonHeader(
    portrait: @Composable (Modifier) -> Unit,
    content: @Composable ColumnScope.() -> Unit,
) {
    // Keep the first filmography row anchored for either a short or a five-line bio.
    if (narrow()) {
        Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
            portrait(Modifier.align(Alignment.CenterHorizontally).width(112.dp).aspectRatio(PosterAspect).clip(Corners).background(Panel))
            content()
        }
        return
    }
    Row(Modifier.heightIn(min = 234.dp), horizontalArrangement = Arrangement.spacedBy(22.dp)) {
        portrait(Modifier.width(140.dp).aspectRatio(PosterAspect).clip(Corners).background(Panel))
        Column(
            Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            content = content,
        )
    }
}

@Composable
internal fun PersonPage(api: Api, id: Int, open: (Obj) -> Unit) {
    var retry by remember { mutableIntStateOf(0) }
    var failed by remember { mutableStateOf(false) }
    var filmography by remember { mutableStateOf<Filmography?>(null) }
    LaunchedEffect(id, retry, api.catalogueRevision) {
        failed = false
        try {
            val response = api.get("people/$id?language=${api.language}")
            filmography = withContext(Dispatchers.Default) { Filmography(response) }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            failed = true
        }
    }
    if (failed) return Failure { retry++ }
    val data = filmography ?: return PersonSkeleton()
    val p = data.person
    var expanded by rememberSaveable { mutableStateOf(false) }
    val locale = androidx.compose.ui.platform.LocalConfiguration.current.locales[0]
    val bio = p.str("biography")
    val dates =
        remember(p, locale) {
            val birth = p.str("birthday")
            val death = p.str("deathday")
            val age = runCatching {
                java.time.Period.between(
                        java.time.LocalDate.parse(birth),
                        if (death.isBlank()) java.time.LocalDate.now()
                        else java.time.LocalDate.parse(death),
                    )
                    .years
            }
                .getOrNull()
            val lifespan =
                listOf(birth, death)
                    .map { releaseDate(it, locale) }
                    .filter { it.isNotBlank() }
                    .joinToString(" – ") +
                    if (age != null && age >= 0)
                        " (" + api.context.resources.getQuantityString(R.plurals.age_years, age, age) + ")"
                    else ""
            listOf(lifespan, p.str("birthplace")).filter { it.isNotBlank() }.joinToString(" · ")
        }
    val labels = listOf(tr(R.string.available), tr(R.string.appearances), tr(R.string.crew))
    val expandable = bio.length > 200 || bio.count { it == '\n' } >= 5
    val grid = rememberLazyGridState()
    val moreFocus = remember { FocusRequester() }
    // Returning the header to composition while scrolling must not steal focus from the posters.
    LaunchedEffect(grid) {
        if (expandable && !grid.canScrollBackward) {
            withFrameNanos {}
            if (
                !grid.canScrollBackward &&
                    grid.layoutInfo.visibleItemsInfo.firstOrNull()?.index == 0
            )
                moreFocus.requestFocus()
        }
    }
    // Without a biography action, the first poster follows the intro and section heading.
    LazyVerticalGrid(
        GridCells.Fixed(gridColumns()),
        Modifier.fillMaxSize().revealTopOnFocus(grid, firstControl = if (expandable) 0 else 2),
        state = grid,
        contentPadding = personPadding,
        horizontalArrangement = readerColumns,
        verticalArrangement = personRows,
    ) {
        item(span = { GridItemSpan(maxLineSpan) }) {
            PersonHeader({ portrait ->
                AsyncImage(
                    api.art(p.str("portrait")),
                    null,
                    portrait,
                    contentScale = ContentScale.Crop,
                )
            }) {
                Text(p.str("name"), fontSize = 26.sp, fontWeight = FontWeight.Bold)
                val profession =
                    when (p.str("known_for_department")) {
                        "Acting" ->
                            tr(
                                if (p.str("gender") == "female") R.string.actress
                                else R.string.actor
                            )
                        "Directing" ->
                            tr(
                                if (p.str("gender") == "female") R.string.directress
                                else R.string.film_director
                            )
                        else -> p.str("known_for_department")
                    }
                if (profession.isNotBlank()) Text(profession, fontSize = 16.sp)
                if (dates.isNotBlank()) Text(dates, color = Muted, fontSize = 13.sp)
                if (bio.isNotBlank())
                    Text(
                        bio,
                        maxLines = if (expanded) Int.MAX_VALUE else 5,
                        overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis,
                        fontSize = 14.sp,
                        lineHeight = 20.sp,
                    )
                if (expandable)
                    CatalogueButton(
                        tr(if (expanded) R.string.less_text else R.string.more_text),
                        Modifier.focusRequester(moreFocus),
                        tab = true,
                    ) {
                        expanded = !expanded
                    }
            }
        }
        section(labels[0], data.available, api, open)
        data.groups.forEachIndexed { index, cards -> section(labels[index + 1], cards, api, open) }
    }
}

@Composable
fun SearchGrid(api: Api, open: (Obj) -> Unit) {
    var query by rememberSaveable { mutableStateOf("") }
    val term = query.trim()
    var local by remember(term, api.catalogueRevision) { mutableStateOf(emptyList<Obj>()) }
    var remote by remember(term) { mutableStateOf(emptyList<Obj>()) }
    var loadingLocal by remember(term, api.catalogueRevision) { mutableStateOf(true) }
    var loadingRemote by remember(term) { mutableStateOf(true) }
    var moreLocal by remember(term, api.catalogueRevision) { mutableStateOf(false) }
    var moreRemote by remember(term) { mutableStateOf(false) }
    var page by remember(term) { mutableIntStateOf(1) }
    var localPage by remember(term, api.catalogueRevision) { mutableIntStateOf(0) }
    var localError by remember(term) { mutableStateOf(false) }
    var remoteError by remember(term) { mutableStateOf(false) }
    var localRetry by remember(term) { mutableIntStateOf(0) }
    var remoteRetry by remember(term) { mutableIntStateOf(0) }
    val encoded = URLEncoder.encode(term, "UTF-8")
    LaunchedEffect(term, localPage, localRetry, api.catalogueRevision) {
        if (term.isBlank()) return@LaunchedEffect
        if (localPage == 0) delay(300)
        try {
            val result =
                api.rows("items?q=$encoded&available_titles=true&skip=${localPage*48}&limit=49")
            local = (local + result.take(48)).distinctBy { it.destination() }
            moreLocal = result.size > 48
            localError = false
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            localError = true
        } finally {
            loadingLocal = false
        }
    }
    LaunchedEffect(term, page, remoteRetry) {
        if (term.isBlank()) return@LaunchedEffect
        if (page == 1) delay(300)
        try {
            val result = api.get("discovery/search?q=$encoded&language=${api.language}&page=$page")
            remote = (remote + result.list("results")).distinctBy { it.str("kind") + it.str("id") }
            moreRemote = result.str("has_more") == "true" && page < 500
            remoteError = result.str("offline") == "true"
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            remoteError = true
        } finally {
            loadingRemote = false
        }
    }
    val people =
        remember(remote) {
            remote
                .filter { it.str("kind") == "person" }
                .map { Actor(it.str("name"), "", it.str("portrait"), it.int("id")) }
        }
    val titles =
        remember(remote) {
            remote
                .filter { it.str("kind") != "person" }
                .map { Obj(it + json("tmdb_id" to it.int("id"))) }
        }
    val localLabel = tr(R.string.in_library)
    val remoteLabel = tr(R.string.outside_library)
    Column(Modifier.fillMaxSize()) {
        OutlinedTextField(
            query,
            { query = it.take(200) },
            Modifier.padding(32.dp, 12.dp).fillMaxWidth().initialFocus().remoteInput(),
            shape = Corners,
            singleLine = true,
            placeholder = { Text(tr(R.string.search)) },
        )
        if (term.isBlank()) return@Column
        // A faster discovery response must not be pushed down once local results arrive.
        val waitingForLocal = loadingLocal && local.isEmpty() && !localError
        val waitingForRemote = loadingRemote && remote.isEmpty() && !remoteError
        key(term) {
            val grid = rememberLazyGridState()
            val headingFirst =
                local.isNotEmpty() || (!localError && people.isEmpty() && titles.isNotEmpty())
            val columns = gridColumns()
            LazyVerticalGrid(
                GridCells.Fixed(columns),
                Modifier.fillMaxSize()
                    .revealTopOnFocus(grid, firstControl = if (headingFirst) 1 else 0),
                state = grid,
                contentPadding = PaddingValues(readerInset, 10.dp),
                horizontalArrangement = readerColumns,
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                if (waitingForLocal) {
                    loadingSection(columns)
                    return@LazyVerticalGrid
                }
                section(localLabel, local, api, open)
                if (localError || moreLocal || loadingLocal)
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        if (localError) CatalogueButton(tr(R.string.retry)) { localRetry++ }
                        else {
                            if (moreLocal)
                                LaunchedEffect(localPage) {
                                    moreLocal = false
                                    loadingLocal = true
                                    localPage++
                                }
                            LinearProgressIndicator()
                        }
                    }
                if (waitingForRemote && !moreRemote) {
                    loadingSection(columns)
                    return@LazyVerticalGrid
                }
                if (people.isNotEmpty())
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        Column { CastRow(api, people, open, tr(R.string.people)) }
                    }
                section(remoteLabel, titles, api, open)
                if (remoteError || moreRemote || loadingRemote)
                    item(span = { GridItemSpan(maxLineSpan) }) {
                        if (remoteError) CatalogueButton(tr(R.string.retry)) { remoteRetry++ }
                        else {
                            if (moreRemote)
                                LaunchedEffect(page) {
                                    moreRemote = false
                                    loadingRemote = true
                                    page++
                                }
                            LinearProgressIndicator()
                        }
                    }
                if (
                    local.isEmpty() &&
                        remote.isEmpty() &&
                        !moreLocal &&
                        !moreRemote &&
                        !remoteError &&
                        !localError
                )
                    item { Text(tr(R.string.empty)) }
            }
        }
    }
}
