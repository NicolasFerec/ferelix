package app.ferelix

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.withContext

data class ShelfData(
    val key: String,
    val name: String,
    val cards: List<Obj>,
    val browse: Obj? = null,
)

data class HomeState(
    val libraries: List<Obj> = emptyList(),
    val shelves: List<ShelfData> = emptyList(),
    val error: Boolean = false,
    val loaded: Boolean = false,
)

internal fun Obj.shelf(api: Api, inLibrary: Boolean = false): ShelfData {
    val library = str("library_name")
    val cards = list("items")
    val name =
        if (str("name") == "Recently Released in %LIBRARY_NAME%") {
            when {
                !inLibrary -> api.context.getString(R.string.released_in, library)
                cards.firstOrNull()?.str("kind") == "series" -> api.context.getString(R.string.recent_series)
                else -> api.context.getString(R.string.recent_movies)
            }
        } else if (str("name").startsWith("Recently Added")) {
            if (library.isNotBlank() && library in str("display_name"))
                api.context.getString(R.string.added_in, library)
            else api.context.getString(R.string.added)
        } else str("display_name").ifBlank { str("name") }
    return ShelfData(
        "row:${int("playlist_id")}:${int("library_id")}",
        name,
        cards,
        json(
            "kind" to "shelf",
            "library_id" to int("library_id"),
            "playlist_id" to int("playlist_id"),
            "title" to name,
            "browse" to obj("browse"),
            "seed" to str("shuffle_seed"),
        ),
    )
}

internal fun ShelfData.visibleCards() =
    copy(cards = cards.filter { it.str("remote") != "true" }.distinctBy { it.str("kind") + it.str("id") })

class HomeModel : ViewModel() {
    private val current = MutableStateFlow(HomeState())
    val state = current.asStateFlow()

    private val seed = kotlin.random.Random.nextInt(Int.MAX_VALUE)
    private var headerLoad: Deferred<Unit>? = null

    // The header is shared with Watchlist and Search, even when Home leaves composition.
    internal suspend fun refreshHeader(api: Api) {
        val pending =
            headerLoad?.takeIf { it.isActive }
                ?: viewModelScope
                    .async {
                        val request = async { api.rows("libraries") }
                        if (!current.value.loaded) {
                            val snapshot = api.homeCache.read()
                            if (snapshot != null) {
                                api.ensureAccess()
                                if (!current.value.loaded) current.value = snapshot
                            }
                        }
                        val libraries = request.await()
                        current.value = current.value.copy(libraries = libraries)
                    }
                    .also { headerLoad = it }
        pending.await()
    }

    suspend fun refresh(api: Api) {
        current.value = current.value.copy(error = false)
        try {
            // Api.call coalesces token renewal. Read the session snapshot at
            // the same time and keep the focused shelf stable on refresh.
            val shelves = coroutineScope {
                val header = async { refreshHeader(api) }
                val resume = async { api.rows("items/resume") }
                val next = async { api.rows("items/next-up?episodes_only=true") }
                val rows = async {
                    val response = api.rows("homepage/rows?seed=$seed")
                    val shelves = withContext(Dispatchers.Default) {
                        response.map { it.shelf(api).visibleCards() }.filter { it.cards.isNotEmpty() }
                    }
                    if (!current.value.loaded && shelves.isNotEmpty())
                        current.value = current.value.copy(shelves = shelves, loaded = true)
                    shelves
                }
                val label = api.context.getString(R.string.resume)
                val active = resume.await()
                val first = ShelfData("resume", label, active).visibleCards()
                if (!current.value.loaded && first.cards.isNotEmpty())
                    current.value = current.value.copy(shelves = listOf(first), loaded = true)
                val continued =
                    ShelfData("resume", label, continueWatching(active, next.await())).visibleCards()
                if (!current.value.loaded && continued.cards.isNotEmpty())
                    current.value = current.value.copy(shelves = listOf(continued), loaded = true)
                val updated = (listOf(continued) + rows.await()).filter { it.cards.isNotEmpty() }
                header.await()
                updated
            }
                .ifEmpty {
                    val recent = api.rows("items?available_titles=true&sort=added&limit=18")
                    if (recent.isEmpty()) emptyList()
                    else listOf(ShelfData("recent", api.context.getString(R.string.added), recent))
                }
            current.value = current.value.copy(shelves = shelves, loaded = true)
            api.homeCache.write(current.value)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            current.value = current.value.copy(error = true)
        }
    }
}

internal fun continueWatching(resume: List<Obj>, next: List<Obj>): List<Obj> {
    val activeSeries = resume.mapNotNull { it.int("series_id") }.toSet()
    return resume + next.filter {
        it.str("kind") == "episode" && it.int("series_id") !in activeSeries
    }
}
