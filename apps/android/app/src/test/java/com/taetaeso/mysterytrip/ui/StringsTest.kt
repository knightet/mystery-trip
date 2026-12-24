package com.taetaeso.mysterytrip.ui

import org.junit.Assert.assertEquals
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

class StringsTest {

    private val placeholder = Regex("""%\d+\$[a-z]""")

    private fun strings(folder: String): Map<String, String> {
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder()
            .parse(File("src/main/res/$folder/strings.xml"))
            .getElementsByTagName("string")
        return (0 until nodes.length)
            .map { nodes.item(it) as Element }
            .filterNot { it.getAttribute("translatable") == "false" }
            .associate { it.getAttribute("name") to it.textContent }
    }

    @Test
    fun `Korean and English have the same strings with the same values to fill in`() {
        fun shape(folder: String) =
            strings(folder).mapValues { (_, text) -> placeholder.findAll(text).map { it.value }.toSet() }

        assertEquals(shape("values"), shape("values-en"))
    }

    @Test
    fun `bold words have a mark before and after them, in both languages`() {
        fun marked(folder: String) = strings(folder).filterValues { "**" in it }

        assertEquals(marked("values").keys, marked("values-en").keys)
        (marked("values").values + marked("values-en").values).forEach { assertEquals(it, 1, it.split("**").size % 2) }
    }
}
