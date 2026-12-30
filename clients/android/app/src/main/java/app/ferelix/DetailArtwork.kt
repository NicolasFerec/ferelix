package app.ferelix

import androidx.compose.runtime.*
import coil3.imageLoader
import coil3.memory.MemoryCache
import coil3.request.ImageRequest
import kotlinx.coroutines.delay

// Share versioned images across grids, shelves and detail screens within a paired account.
internal fun artworkKey(session: String, path: String): String? =
    if (path.startsWith("/api/v1/") && "?v=" in path) "$session:$path" else null

internal fun Api.artworkRequest(path: String, url: String): ImageRequest.Builder =
    ImageRequest.Builder(context).data(url).apply {
        artworkKey(sessionId, path)?.let { memoryCacheKey(it).diskCacheKey(it) }
    }

@Composable
internal fun posterModel(api: Api, path: String, detail: Boolean = false): ImageRequest? {
    val url = api.art(path) ?: return null
    return remember(api, path, url, detail) {
        val request = api.artworkRequest(path, url)
        val key = artworkKey(api.sessionId, path)
        if (detail && key != null && path.substringBefore('?').endsWith("/images/poster")) {
            // Wide cards use the original URL at a smaller decode size.
            val cache = api.context.imageLoader.memoryCache
            val preview = MemoryCache.Key("$key&card=true")
            val placeholder = if (cache?.get(preview) != null) preview else MemoryCache.Key(key)
            request.placeholderMemoryCacheKey(placeholder).error { cache?.get(placeholder)?.image }
        }
        request.build()
    }
}

internal class ArtworkLoad(present: Boolean) {
    var pending by mutableStateOf(present)
        private set

    fun finish() {
        pending = false
    }
}

internal suspend fun releaseStalledArtwork(poster: ArtworkLoad, backdrop: ArtworkLoad) {
    delay(1200)
    poster.finish()
    backdrop.finish()
}
