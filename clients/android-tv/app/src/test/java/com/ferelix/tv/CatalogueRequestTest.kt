package com.ferelix.tv

import java.net.InetAddress
import java.net.ServerSocket
import kotlinx.coroutines.*
import okhttp3.OkHttpClient
import okhttp3.Request
import org.junit.Assert.*
import org.junit.Test

class CatalogueRequestTest {
    @Test
    fun leavingAReadClosesAnOutstandingResponse() = runBlocking {
        ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { server ->
            server.soTimeout = 4000
            val request =
                Request.Builder().url("http://127.0.0.1:${server.localPort}/items").build()
            val call = OkHttpClient().newCall(request)
            val read = launch(Dispatchers.IO) { call.readJson() }
            server.accept().use { socket ->
                socket.soTimeout = 4000
                val lines = socket.getInputStream().bufferedReader()
                assertTrue(lines.readLine().startsWith("GET /items "))
                while (!lines.readLine().isNullOrEmpty()) {
                    /* drain headers */
                }
                withTimeout(3000) { read.cancelAndJoin() }
                assertTrue(call.isCanceled())
                assertEquals(-1, lines.read())
            }
        }
    }
}
