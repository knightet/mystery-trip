package com.taetaeso.mysterytrip.ui.parts

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** Reads the timetable the server is filled from. A new terminal without an English name fails here. */
class RideNamesTest {

    private val repo = File(checkNotNull(System.getProperty("contracts.dir"))).parentFile.parentFile

    private fun values(file: String, key: String): Set<String> =
        Regex(""""$key": "([^"]+)"""").findAll(File(repo, file).readText()).map { it.groupValues[1] }.toSet()

    @Test
    fun `every terminal in the timetable has a name in both languages`() {
        val used = listOf("db/seed/transit_timetable.json", "db/seed/direct_routes.json")
            .flatMap { values(it, "from_terminal") + values(it, "to_terminal") }.toSet()
        assertTrue(used.size > 10)
        assertEquals(emptyList<String>(), used.filter { terminalText(it) == null })
    }

    @Test
    fun `every ride that needs a ticket has a name in both languages`() {
        val file = File(repo, "packages/contracts/config/booking.json").readText()
        val modes = Regex(""""booking_modes":\s*\[([^\]]*)]""").find(file)!!.groupValues[1]
            .split(",").map { it.trim().trim('"') }
        assertTrue(modes.isNotEmpty())
        assertEquals(emptyList<String>(), modes.filter { rideModeText(it) == null })
    }

    @Test
    fun `a name we do not know stays as it is`() = assertNull(terminalText("없는터미널"))
}
