package app.ferelix

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.*
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.*
import coil3.compose.AsyncImage
import kotlinx.coroutines.CancellationException

internal fun List<ShelfData>.libraryPosters(id: Int, width: Int): List<String> =
    asSequence()
        .filter { it.browse?.int("library_id") == id }
        .flatMap { it.cards }
        .mapNotNull { card ->
            val info = card.posterInfo()
            if (info.landscape) null else card.cardPath(info, width).takeIf { it.isNotBlank() }
        }
        .distinct()
        .take(2)
        .toList()

@Composable
internal fun LibraryDirectory(
    api: Api,
    state: HomeState,
    refresh: suspend () -> Unit,
    open: (String) -> Unit,
) {
    var retry by remember { mutableIntStateOf(0) }
    var loading by remember { mutableStateOf(true) }
    var error by remember { mutableStateOf(false) }
    LaunchedEffect(api, retry, api.catalogueRevision) {
        loading = true
        error = false
        try {
            refresh()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            error = true
        } finally {
            loading = false
        }
    }
    Column(Modifier.fillMaxSize().padding(horizontal = 16.dp)) {
        Text(
            tr(R.string.libraries),
            Modifier.padding(top = 14.dp, bottom = 20.dp).semantics { heading() },
            color = Color.White,
            fontSize = 28.sp,
            fontWeight = FontWeight.Bold,
        )
        when {
            state.libraries.isNotEmpty() ->
                LazyVerticalGrid(
                    columns = GridCells.Adaptive(280.dp),
                    horizontalArrangement = Arrangement.spacedBy(14.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                    contentPadding = PaddingValues(bottom = 20.dp),
                ) {
                    items(state.libraries, key = { it.str("id") }) { library ->
                        val width = with(LocalDensity.current) { 76.dp.roundToPx() }
                        val posters =
                            remember(state.shelves, library, width) {
                                state.shelves.libraryPosters(
                                    requireNotNull(library.int("id")),
                                    width,
                                )
                            }
                        LibraryTile(api, library, posters) { open(libraryRoute(library)) }
                    }
                }
            loading -> Busy()
            error -> Failure { retry++ }
            else -> Text(tr(R.string.libraries_empty), color = Muted)
        }
    }
}

@Composable
private fun LibraryTile(api: Api, library: Obj, posters: List<String>, open: () -> Unit) {
    val movie = library.str("library_type") == "movie"
    val icon = if (movie) Glyph.Trailer else Glyph.VideoTrack
    val accent = if (movie) Highlight else Color(0xffb8a5ff)
    val shape = RoundedCornerShape(14.dp)
    Box(
        Modifier.fillMaxWidth()
            .clip(shape)
            .background(Brush.horizontalGradient(listOf(Panel, accent.copy(.22f))))
            .border(1.dp, accent.copy(.16f), shape)
            .clickable(role = Role.Button, onClick = open)
    ) {
        Box(
            Modifier.align(Alignment.CenterEnd).padding(end = 16.dp),
            contentAlignment = Alignment.Center,
        ) {
            if (posters.isEmpty()) Symbol(icon, accent.copy(.2f), 76.dp)
            posters.asReversed().forEachIndexed { index, path ->
                val behind = index == 0 && posters.size > 1
                AsyncImage(
                    api.art(path),
                    null,
                    Modifier.offset(x = if (!behind && posters.size > 1) (-32).dp else 0.dp)
                        .rotate(if (behind) 9f else -6f)
                        .size(76.dp, 114.dp)
                        .shadow(6.dp, Corners)
                        .clip(Corners)
                        .background(Panel),
                    contentScale = ContentScale.Crop,
                )
            }
        }
        Column(
            Modifier.heightIn(min = 144.dp)
                .padding(
                    start = 18.dp,
                    end = if (posters.size > 1) 140.dp else 108.dp,
                    top = 18.dp,
                    bottom = 18.dp,
                ),
            verticalArrangement = Arrangement.Center,
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                Symbol(icon, accent, 18.dp)
                Text(
                    tr(if (movie) R.string.library_movies else R.string.library_shows),
                    color = accent,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
            Spacer(Modifier.height(8.dp))
            Text(
                library.str("name"),
                color = Color.White,
                fontWeight = FontWeight.Bold,
                fontSize = 22.sp,
                lineHeight = 27.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}
