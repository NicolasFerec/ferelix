package app.ferelix

import androidx.test.platform.app.InstrumentationRegistry
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.runBlocking
import org.junit.Test

class SessionRecoveryTest {
    @Test
    fun interruptedServerKeepsPairingButRevocationRemovesIt() = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val tokens = json("user" to json("id" to 123), "refresh_token" to "old", "access_token" to "access")
        ServerSocket(0, 4, InetAddress.getByName("127.0.0.1")).use { listener ->
            listener.soTimeout = 10000
            val url = "http://127.0.0.1:${listener.localPort}"
            val initial = Api(context, url)
            initial.accept(tokens)
            suspend fun restored() = Api.restoreAll(context).singleOrNull { it.sessionId == initial.sessionId }
            val requests = FutureTask {
                fun reply(path: String, status: Int, body: String, token: String? = null) {
                    listener.accept().use { socket ->
                        socket.soTimeout = 5000
                        val reader = socket.getInputStream().bufferedReader()
                        check(reader.readLine() == path + " HTTP/1.1")
                        var length = 0
                        while (true) {
                            val header = reader.readLine()
                            if (header.isEmpty()) break
                            if (header.startsWith("Content-Length:", true)) length = header.substringAfter(':').trim().toInt()
                        }
                        val sent = CharArray(length) { reader.read().toChar() }.concatToString()
                        if (token != null) check(sent == json("refresh_token" to token).toString())
                        val headers = "HTTP/1.1 $status Test\r\nConnection: close\r\nContent-Length: ${body.length}\r\n\r\n"
                        socket.getOutputStream().write((headers + body).toByteArray())
                    }
                }
                val refresh = "POST /api/v1/auth/refresh"
                val setup = "GET /api/v1/setup/status"
                reply(refresh, 503, "{}", "old")
                reply(refresh, 401, "{}", "old")
                reply(setup, 200, """{"setup_complete":false}""")
                reply(refresh, 200, tokens.toString().replace("old", "new"), "old")
                reply(refresh, 401, "{}", "new")
                reply(setup, 200, """{"setup_complete":true}""")
            }
            Thread(requests).start()
            try {
                repeat(2) {
                    val api = checkNotNull(restored())
                    check(runCatching { api.ensureAccess() }.isFailure)
                    check(!api.expired)
                }
                checkNotNull(restored()).ensureAccess()
                val revoked = checkNotNull(restored())
                check(runCatching { revoked.ensureAccess() }.isFailure)
                requests.get(10, TimeUnit.SECONDS)
                check(revoked.expired && restored() == null)
            } finally {
                initial.forgetLocal()
            }
        }
    }
}
