package app.ferelix

import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import coil3.imageLoader
import coil3.request.ImageRequest
import coil3.size.Scale
import kotlin.math.roundToInt
import kotlinx.coroutines.*
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit

// Owned by one signed-in Api. Never use preview data in place of a fresh detail/playback request.
internal class PreviewHistory(val revision: Int, val locale: String, private val capacity: Int = 64) {
    private val entries = object : LinkedHashMap<String, Obj>(capacity, .75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Obj>) = size > capacity
    }

    operator fun get(route: String) = entries[route]
    operator fun set(route: String, item: Obj) {
        entries[route] = item
    }
}

// Accessed on the UI dispatcher. Only the API calls switch to IO. A change of focus
// can adopt a request already started by prefetch without starting another one.
internal class PreviewRequests(
    private val scope: CoroutineScope,
    private val history: PreviewHistory,
    private val fetch: suspend (String) -> Obj,
) {
    private val pending = mutableMapOf<String, Deferred<Obj?>>()
    private val background = Semaphore(2)

    fun keepOnly(routes: Set<String>) {
        for (route in pending.keys.toList()) {
            if (route !in routes) pending.remove(route)?.cancel()
        }
    }

    fun cached(card: Obj): Obj? {
        val route = card.destination()
        return if (route.startsWith("item/") || route.startsWith("remote/")) history[route] else card
    }

    suspend fun load(card: Obj): Obj? {
        cached(card)?.let { return it }
        val route = card.destination()
        pending[route]?.let { return it.await() }
        lateinit var request: Deferred<Obj?>
        request = scope.async(start = CoroutineStart.LAZY) {
            try {
                fetch(route).also { history[route] = it }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                null // The focused card can fall back to its own data. Retry on the next visit.
            } finally {
                if (pending[route] === request) pending.remove(route)
            }
        }
        pending[route] = request
        return request.await()
    }

    suspend fun prefetch(card: Obj): Obj? = background.withPermit { load(card) }
}

private val previewFields = setOf(
    "title", "kind", "year", "overview", "tagline", "series_preview", "season_number",
    "episode_number", "genres", "age_rating", "duration_seconds", "backdrop_url",
)

internal suspend fun Api.previewDetails(route: String): Obj {
    val item = if (route.startsWith("item/")) get("items/${route.substringAfter('/')}")
    else {
        val parts = route.split('/')
        remoteTitle(parts[1], parts[2].toInt())
    }
    // Do not retain cast, media files, tracks or playback state on a low-memory TV.
    return Obj(item.filterKeys { it in previewFields })
}

internal fun previewNeighbors(
    shelves: List<ShelfData>,
    index: Int,
    routes: Map<String, String>,
): List<Obj> {
    val row = shelves.getOrNull(index) ?: return emptyList()
    val route = routes[row.key]
    val column = when (route) {
        MORE_CARD -> row.cards.size
        null -> 0
        else -> row.cards.indexOfFirst { it.destination() == route }.coerceAtLeast(0)
    }
    val current = row.cards.getOrNull(column)?.destination()
    val adjacent = listOfNotNull(shelves.getOrNull(index - 1), shelves.getOrNull(index + 1))
    // Focus restoration can choose the previously visited poster, while directional
    // search prefers the aligned column. Prepare both without duplicating requests.
    val previous = adjacent.mapNotNull { other ->
        val last = routes[other.key] ?: return@mapNotNull null
        other.cards.firstOrNull { it.destination() == last }
    }
    val aligned = adjacent.mapNotNull { other ->
        other.cards.getOrNull(column) ?: other.cards.lastOrNull()
    }
    val horizontal = listOfNotNull(row.cards.getOrNull(column - 1), row.cards.getOrNull(column + 1))
    return (aligned + horizontal + previous)
        .distinctBy { it.destination() }
        .filter { it.destination() != current }
}

@Composable
internal fun PrefetchPreviews(
    api: Api,
    requests: PreviewRequests,
    shelves: List<ShelfData>,
    active: Int,
    routes: Map<String, String>,
    width: Int,
    height: Int,
) {
    val row = shelves.getOrNull(active) ?: return
    val current = routes[row.key] ?: row.cards.firstOrNull()?.destination() ?: return
    LaunchedEffect(requests, shelves, active, current, width, height) {
        val neighbors = previewNeighbors(shelves, active, routes)
        requests.keepOnly(neighbors.mapTo(mutableSetOf(current)) { it.destination() })
        // Avoid speculative requests for every card during D-pad repeats.
        delay(140)
        for (card in neighbors) launch {
            val item = requests.prefetch(card) ?: return@launch
            val path = item.str("backdrop_url").ifBlank { card.posterInfo(true).url }
            val image = api.art(path) ?: return@launch
            api.context.imageLoader.execute(
                ImageRequest.Builder(api.context).data(image)
                    .size((width * .62f).roundToInt().coerceAtLeast(1), height)
                    .scale(Scale.FILL).build()
            )
        }
    }
}
