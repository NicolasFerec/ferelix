package app.ferelix

import android.util.AtomicFile
import java.io.File
import kotlinx.coroutines.*
import kotlinx.serialization.json.*

private const val MAX_BYTES = 2 * 1024 * 1024
private const val MAX_AGE = 30 * 60 * 1000L

internal fun HomeState.snapshot(locale: String): Obj =
    json(
        "locale" to locale,
        "libraries" to
            JsonArray(
                libraries.map {
                    json(
                        "id" to it.int("id"),
                        "name" to it.str("name"),
                        "library_type" to it.str("library_type"),
                    )
                }
            ),
        "shelves" to
            JsonArray(
                shelves.take(12).map {
                    json(
                        "key" to it.key,
                        "browse" to it.browse,
                        "name" to it.name,
                        "cards" to JsonArray(it.cards.take(20)),
                    )
                }
            ),
    )

internal fun Obj.homeState(locale: String): HomeState? {
    if (str("locale") != locale) return null
    val shelves =
        list("shelves").map {
            ShelfData(it.str("key"), it.str("name"), it.list("cards"), it.obj("browse"))
        }
    if (shelves.isEmpty() || shelves.any { it.key == "next" || it.key == "recent" }) return null
    return HomeState(list("libraries"), shelves, loaded = true)
}

// The random session ID is restored with the encrypted credentials, never derived from a token.
internal class HomeCache(private val file: File, private val locale: String) {
    suspend fun read(): HomeState? =
        withContext(Dispatchers.IO) {
            if (
                file.length() !in 1L..MAX_BYTES.toLong() ||
                    System.currentTimeMillis() - file.lastModified() !in 0..MAX_AGE
            )
                return@withContext null
            runCatching { Json.parseToJsonElement(file.readText()).jsonObject.homeState(locale) }
                .getOrNull()
        }

    suspend fun write(state: HomeState) =
        withContext(Dispatchers.IO) {
            val bytes = state.snapshot(locale).toString().toByteArray()
            if (bytes.size > MAX_BYTES) {
                file.delete()
                return@withContext
            }
            val cache = AtomicFile(file)
            try {
                val stream = cache.startWrite()
                try {
                    stream.write(bytes)
                    cache.finishWrite(stream)
                } catch (e: java.io.IOException) {
                    cache.failWrite(stream)
                }
            } catch (_: java.io.IOException) {
                /* Cache is optional. */
            }
        }

    suspend fun clear() = withContext(Dispatchers.IO) { AtomicFile(file).delete() }
}
