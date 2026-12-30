@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import android.content.Context
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.media3.datasource.TransferListener
import androidx.media3.datasource.cache.Cache
import androidx.media3.datasource.cache.CacheDataSource
import androidx.media3.datasource.cache.LeastRecentlyUsedCacheEvictor
import androidx.media3.datasource.cache.SimpleCache
import java.io.Closeable
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.UUID
import kotlinx.coroutines.*

private const val MIB = 1024L * 1024
private val mediaPath = Regex("""/api/v1/(stream/[0-9]+|hls/[^/]+/segment_[0-9]+\.(ts|m4s))""")

internal fun rewindCapacity(free: Long): Long =
    (free / 5).coerceAtMost(384 * MIB).takeIf { it >= 64 * MIB } ?: 0L

// One private cache per player. Never persist the session credential or cache a live playlist.
internal class RewindCache(context: Context, private val network: DataSource.Factory) :
    DataSource.Factory, Closeable {
    private val app = context.applicationContext
    private var folder: File? = null
    private var cache: SimpleCache? = null
    @Volatile private var disabled = false

    companion object {
        private var cleaned = false

        @Synchronized
        private fun directory(context: Context): File {
            val root = File(context.cacheDir, "playback-rewind")
            if (!cleaned) {
                // A killed process may not have had a chance to release its cache.
                root.listFiles()?.forEach { it.deleteRecursively() }
                cleaned = true
            }
            return File(root, UUID.randomUUID().toString())
        }
    }

    // Only called on Media3 loader threads. Cache initialization must not delay player creation.
    @Synchronized
    private fun cached(): DataSource? {
        if (disabled) return null
        return try {
            val store = cache ?: run {
                val limit = rewindCapacity(app.cacheDir.usableSpace)
                if (limit == 0L) {
                    disabled = true
                    return null
                }
                @Suppress("DEPRECATION")
                val local =
                    SimpleCache(directory(app).also { folder = it }, LeastRecentlyUsedCacheEvictor(limit))
                cache = local
                local.checkInitialization()
                local
            }
            CacheDataSource.Factory()
                .setCache(store)
                .setUpstreamDataSourceFactory(network)
                .setCacheKeyFactory { spec ->
                    MessageDigest.getInstance("SHA-256").digest(spec.uri.toString().toByteArray()).toHexString()
                }
                .setFlags(CacheDataSource.FLAG_IGNORE_CACHE_ON_ERROR)
                .createDataSource()
        } catch (_: IOException) {
            disabled = true
            null
        }
    }

    @Synchronized
    override fun close() {
        disabled = true
        val store = cache ?: return
        cache = null
        CoroutineScope(Dispatchers.IO).launch {
            store.release()
            folder?.deleteRecursively()
        }
    }

    override fun createDataSource(): DataSource = object : DataSource {
        private val listeners = mutableListOf<TransferListener>()
        private var active: DataSource? = null
        private var cachedSource: DataSource? = null
        private var upstream: DataSource? = null

        override fun addTransferListener(listener: TransferListener) {
            listeners.add(listener)
            cachedSource?.addTransferListener(listener)
            upstream?.addTransferListener(listener)
        }

        private fun attach(source: DataSource) = source.also { listeners.forEach(it::addTransferListener) }

        // Reuse Media3's sources and their I/O buffers between segments. If storage fails,
        // Media3's normal range retry must go straight to the network for this player.
        private inline fun <T> withCacheFallback(block: () -> T): T =
            try {
                block()
            } catch (error: Cache.CacheException) {
                disabled = true
                throw error
            }

        override fun open(dataSpec: DataSpec): Long {
            val useCache =
                !disabled && dataSpec.httpMethod == DataSpec.HTTP_METHOD_GET &&
                    mediaPath.matches(dataSpec.uri.path.orEmpty())
            if (useCache && cachedSource == null) cachedSource = cached()?.let(::attach)
            val source = if (useCache) cachedSource else null
            val selected = source ?: upstream ?: attach(network.createDataSource()).also { upstream = it }
            active = selected
            // Commit progressive requests in fragments instead of writing one file per movie.
            val spec =
                if (source == null) dataSpec
                else dataSpec.buildUpon()
                    .setFlags(dataSpec.flags or DataSpec.FLAG_ALLOW_CACHE_FRAGMENTATION)
                    .build()
            return withCacheFallback { selected.open(spec) }
        }

        override fun read(buffer: ByteArray, offset: Int, length: Int) =
            withCacheFallback { checkNotNull(active).read(buffer, offset, length) }

        override fun getUri() = active?.uri
        override fun getResponseHeaders() = active?.responseHeaders ?: emptyMap()
        override fun close() {
            val source = active
            active = null
            withCacheFallback { source?.close() }
        }
    }
}
