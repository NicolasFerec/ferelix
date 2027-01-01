package app.ferelix

import java.net.InetAddress
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class DiscoveryTest {
    private val source = InetAddress.getByName("192.168.1.100")

    @Test
    fun acceptsPublicHttpsOrLocalSenderPort() {
        val public = """{"ferelix":1,"nonce":"abc","url":"https://media.example.org:8443/base"}"""
        assertEquals("https://media.example.org:8443/base", discoveryUrl(public, "abc", source))
        val local = """{"ferelix":1,"nonce":"abc","port":8659}"""
        assertEquals("http://192.168.1.100:8659", discoveryUrl(local, "abc", source))
        assertNull(discoveryUrl(local, "stale", source))
        assertNull(discoveryUrl(local, "abc", InetAddress.getByName("8.8.8.8")))
    }

    @Test
    fun rejectsMalformedOrAmbiguousResponses() {
        for (field in listOf(
            """"url":"http://media.example.org"""",
            """"url":"https://user@media.example.org"""",
            """"url":"https://media.example.org?token=x"""",
            """"url":"https://media.example.org","port":8659""",
            """"port":65536""",
            """"port":0""",
            "invalid",
        )) assertNull(discoveryUrl("""{"ferelix":1,"nonce":"abc",$field}""", "abc", source))
    }
}
