package app.ferelix

import java.io.File
import javax.xml.parsers.DocumentBuilderFactory
import org.junit.Assert.*
import org.junit.Test
import org.w3c.dom.Element

class TranslationsTest {
    private fun strings(directory: String): Map<String, String> {
        val values = mutableMapOf<String, String>()
        val parser = DocumentBuilderFactory.newInstance().newDocumentBuilder()
        File("src/main/res/$directory").listFiles()!!.filter { it.extension == "xml" }.forEach { file ->
            val nodes = parser.parse(file).documentElement.childNodes
            for (i in 0 until nodes.length) {
                val node = nodes.item(i) as? Element ?: continue
                if (node.getAttribute("translatable") == "false") continue
                val name = node.getAttribute("name")
                when (node.tagName) {
                    "string" -> values[name] = node.textContent
                    "plurals", "string-array" -> {
                        val items = node.getElementsByTagName("item")
                        for (j in 0 until items.length) {
                            val item = items.item(j) as Element
                            val id = item.getAttribute("quantity").ifEmpty { j.toString() }
                            values["$name/$id"] = item.textContent
                        }
                    }
                }
            }
        }
        return values
    }

    @Test
    fun frenchAndEnglishCoverTheSameMessagesAndArguments() {
        val en = strings("values")
        val fr = strings("values-fr")
        assertTrue(en.isNotEmpty())
        val many = en.keys.filter { it.endsWith("/other") }.map { it.removeSuffix("other") + "many" }
        assertEquals(en.keys + many, fr.keys)
        val informal = Regex("""(?iuU)\b(tu|toi|ton|ta|tes|te)\b|\bt['’]\p{L}""")
        fun arguments(text: String) =
            Regex("""%([0-9]+\$)?[-+0-9.,]*[a-zA-Z]""").findAll(text).map { it.value }.sorted().toList()
        for ((key, text) in fr) {
            val english = en.getValue(key.replace("/many", "/other"))
            assertTrue(key, text.isNotBlank() && english.isNotBlank())
            assertEquals(key, arguments(english), arguments(text))
            assertFalse(key, informal.containsMatchIn(text))
        }
    }
}
