package com.ferelix.tv

import androidx.lifecycle.ViewModel
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

data class ShelfData(val key: String, val name: String, val cards: List<Obj>)

data class HomeState(
    val libraries: List<Obj> = emptyList(),
    val shelves: List<ShelfData> = emptyList(),
    val error: Boolean = false,
    val loaded: Boolean = false,
)

class HomeModel : ViewModel() {
    private val current = MutableStateFlow(HomeState())
    val state = current.asStateFlow()

    suspend fun refresh(api: Api) {
        current.value = current.value.copy(error = false)
        try {
            val libraries = api.rows("libraries")
            val shelves = coroutineScope {
                val resume = async { api.rows("items/resume") }
                val next = async { api.rows("items/next-up") }
                val rows = api.rows("homepage/rows")
                buildList {
                    add(ShelfData("resume", api.context.getString(R.string.resume), resume.await()))
                    add(ShelfData("next", api.context.getString(R.string.next), next.await()))
                    for (row in rows) add(
                        ShelfData(
                            "row:${row.int("playlist_id")}",
                            if (row.str("name").startsWith("Recently Added")) {
                                val library = row.str("library_name")
                                if (library.isNotBlank() && library in row.str("display_name"))
                                    api.context.getString(R.string.added_in, library)
                                else api.context.getString(R.string.added)
                            } else row.str("display_name"),
                            row.list("items"),
                        )
                    )
                }
                    .map { row ->
                        row.copy(
                            cards =
                                row.cards
                                    .filter { it.str("remote") != "true" }
                                    .distinctBy { it.str("kind") + it.str("id") }
                        )
                    }
                    .filter { it.cards.isNotEmpty() }
            }
                .ifEmpty {
                    val recent = api.rows("items?sort=added&limit=18")
                    if (recent.isEmpty()) emptyList()
                    else listOf(ShelfData("recent", api.context.getString(R.string.added), recent))
                }
            current.value = HomeState(libraries, shelves, loaded = true)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            current.value = current.value.copy(error = true)
        }
    }
}
