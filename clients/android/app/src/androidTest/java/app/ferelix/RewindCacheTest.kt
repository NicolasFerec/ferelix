@file:androidx.annotation.OptIn(androidx.media3.common.util.UnstableApi::class)

package app.ferelix

import android.net.Uri
import androidx.media3.datasource.ByteArrayDataSource
import androidx.media3.datasource.DataSource
import androidx.media3.datasource.DataSpec
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test

class RewindCacheTest {
    @Test
    fun rewindReadsLocalRangesButPlaylistsAndNewSessionsUseNetwork() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val bytes = ByteArray(16384) { it.toByte() }
        var requests = 0
        val network = DataSource.Factory {
            ByteArrayDataSource { requests++; bytes }
        }
        RewindCache(context, network).use { cache ->
            val source = cache.createDataSource()
            fun read(path: String, start: Long = 0, token: String = "one") {
                val url = Uri.parse("https://example.test/api/v1/$path?media_token=$token")
                val spec = DataSpec.Builder().setUri(url).setPosition(start).build()
                val output = ByteArray(bytes.size - start.toInt())
                try {
                    source.open(spec)
                    var offset = 0
                    while (offset < output.size) {
                        val count = source.read(output, offset, output.size - offset)
                        assertTrue(count > 0)
                        offset += count
                    }
                    assertArrayEquals(bytes.copyOfRange(start.toInt(), bytes.size), output)
                } finally {
                    source.close()
                }
            }
            for (path in listOf("stream/1", "hls/job/segment_001.ts", "hls/job/segment_002.m4s")) {
                val previous = requests
                read(path)
                read(path, 8192)
                assertEquals(previous + 1, requests)
                read(path, token = "two")
                assertEquals(previous + 2, requests)
            }
            val previous = requests
            repeat(2) { read("hls/job/playlist.m3u8") }
            assertEquals(previous + 2, requests)
        }
    }
}
