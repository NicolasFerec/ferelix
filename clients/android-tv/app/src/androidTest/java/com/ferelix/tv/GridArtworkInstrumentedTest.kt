package com.ferelix.tv

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.dp
import androidx.test.platform.app.InstrumentationRegistry
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.ConcurrentHashMap
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test

class GridArtworkInstrumentedTest {
    @get:Rule val rule = createComposeRule()

    @Test
    fun loadsOnlyNearGridAndReusesArtworkWhenItBecomesVisible() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val bytes =
            context.resources.openRawResource(R.drawable.tmdb_compact).use { it.readBytes() }
        val requests = ConcurrentHashMap<Int, Int>()
        val variants = ConcurrentHashMap.newKeySet<Int>()
        ServerSocket(0, 10, InetAddress.getByName("127.0.0.1")).use { server ->
            val api = Api(context, "http://127.0.0.1:${server.localPort}")
            val entries =
                List(48) { GridEntry(json("poster_url" to "/api/v1/items/$it/images/poster?v=a")) }
            val worker =
                kotlin.concurrent.thread(isDaemon = true) {
                    while (!server.isClosed) {
                        val socket =
                            try {
                                server.accept()
                            } catch (_: java.net.SocketException) {
                                break
                            }
                        socket.use {
                            try {
                                val line =
                                    it.getInputStream().bufferedReader().readLine() ?: return@use
                                val id = line.substringAfter("/items/").substringBefore("/").toInt()
                                if ("&card=true" in line) variants.add(id)
                                requests.merge(id, 1, Int::plus)
                                val output = it.getOutputStream()
                                output.write(
                                    "HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: ${bytes.size}\r\nConnection: close\r\n\r\n"
                                        .toByteArray()
                                )
                                output.write(bytes)
                            } catch (_: java.io.IOException) {
                                /* request cancelled */
                            }
                        }
                    }
                }
            try {
                var row by mutableIntStateOf(0)
                rule.setContent {
                    val state = rememberLazyGridState()
                    LaunchedEffect(row) { state.scrollToItem(row * 6) }
                    GridArtwork(api, state, remember { mapOf(0 to entries) }, 48)
                    LazyVerticalGrid(
                        GridCells.Fixed(6),
                        Modifier.size(480.dp, 95.dp),
                        state = state,
                    ) {
                        items(entries.size) {
                            Box(Modifier.height(100.dp)) { GridImage(entries[it]) }
                        }
                    }
                }
                rule.waitUntil(8000) { entries[17].bitmap != null }
                assertFalse(requests.containsKey(18))
                row = 2
                rule.waitUntil(8000) { entries[29].bitmap != null }
                assertEquals(1, requests[17])
                assertTrue(17 in variants)
                assertNull(entries[0].bitmap)
            } finally {
                server.close()
                worker.join(1000)
            }
        }
    }
}
