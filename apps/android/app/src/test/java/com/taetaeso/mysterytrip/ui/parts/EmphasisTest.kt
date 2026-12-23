package com.taetaeso.mysterytrip.ui.parts

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class EmphasisTest {

    @Test
    fun `what stands between the marks is bold and the marks are gone`() {
        val text = "마지막 장소를 **18:20까지** 떠나요".emphasized()
        assertEquals("마지막 장소를 18:20까지 떠나요", text.text)
        assertEquals(listOf("18:20까지"), text.spanStyles.map { text.text.substring(it.start, it.end) })
    }

    @Test
    fun `a text without marks stays as it is`() {
        val text = "입장료 5,000원".emphasized()
        assertEquals("입장료 5,000원", text.text)
        assertTrue(text.spanStyles.isEmpty())
    }

    @Test
    fun `a notification has no marks`() = assertEquals("Leave by 18:20", "Leave **by 18:20**".withoutMarks())
}
