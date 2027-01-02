package app.ferelix

import androidx.compose.ui.test.*
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.test.platform.app.InstrumentationRegistry
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.FutureTask
import org.junit.Rule
import org.junit.Test

class ServerSelectionTest {
    @get:Rule val rule = createComposeRule()

    @Test
    fun onlyConfiguredServerOpensSignIn() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val tv = isTelevision(context.resources.configuration.uiMode)
        rule.setContent { FerelixTheme { Connect {} } }
        if (tv) rule.onNodeWithText(context.getString(R.string.manual)).performClick()
        val field = rule.onNode(hasSetTextAction())
        val connect = rule.onNode(hasClickAction() and hasText(context.getString(R.string.connect)))
        val next = hasText(context.getString(R.string.add_account))

        fun awaitLabel(label: SemanticsMatcher) {
            rule.waitUntil(5000) { rule.onAllNodes(label).fetchSemanticsNodes().isNotEmpty() }
        }

        ServerSocket(0, 4, InetAddress.getByName("127.0.0.1")).use { listener ->
            listener.soTimeout = 10000
            val address = "http://127.0.0.1:${listener.localPort}/media/"
            field.performTextReplacement(address)
            fun respond(body: String, expected: SemanticsMatcher) {
                val request = FutureTask {
                    listener.accept().use { socket ->
                        val reader = socket.getInputStream().bufferedReader()
                        check(reader.readLine() == "GET /media/api/v1/setup/status HTTP/1.1")
                        while (!reader.readLine().isNullOrEmpty()) {}
                        val headers = "HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: ${body.length}\r\n\r\n"
                        socket.getOutputStream().write((headers + body).toByteArray())
                    }
                }
                Thread(request).start()
                connect.performClick()
                awaitLabel(expected)
                request.get()
            }

            respond("<html/>", hasText(context.getString(R.string.server_unreachable)))
            rule.onNode(next).assertDoesNotExist()
            field.assertTextContains(address)
            respond("""{"setup_complete":false}""", hasText(context.getString(R.string.server_not_ready)))
            rule.onNode(next).assertDoesNotExist()
            respond("""{"setup_complete":true}""", next)
            rule.onNodeWithText(context.getString(R.string.pair)).assertExists()
            rule.onAllNodes(hasSetTextAction()).assertCountEquals(2)
        }
    }
}
