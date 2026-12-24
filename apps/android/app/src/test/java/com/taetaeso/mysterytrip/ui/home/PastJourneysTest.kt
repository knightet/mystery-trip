package com.taetaeso.mysterytrip.ui.home

import com.taetaeso.mysterytrip.data.TripDiary.PastTrip
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.DayOfWeek
import java.time.LocalDate
import java.time.YearMonth

class PastJourneysTest {

    private fun day(text: String) = LocalDate.parse(text)
    private fun trip(code: String, date: String) = PastTrip(code, date, "BUYEO", 4, 3, null, emptyMap())

    @Test
    fun `a week starts on Sunday`() {
        val weeks = YearMonth.of(2026, 12).weeks() // the 1st is a Tuesday
        assertEquals(listOf(null, null, day("2026-12-01")), weeks.first().take(3))
        assertEquals(listOf(day("2026-12-31"), null, null), weeks.last().takeLast(3))
        assertTrue(weeks.all { it.size == 7 })
        assertTrue(weeks.mapNotNull { it.first() }.all { it.dayOfWeek == DayOfWeek.SUNDAY })
    }

    @Test
    fun `every day of a month is there once`() {
        assertEquals((1..28).toList(), YearMonth.of(2026, 2).weeks().flatten().map { it?.dayOfMonth }) // four full weeks
        assertEquals(29, YearMonth.of(2028, 2).weeks().flatten().filterNotNull().size)
        assertEquals("the longest", 6, YearMonth.of(2026, 8).weeks().size)
    }

    @Test
    fun `two trips on one day stay together, the later one first`() {
        val days = listOf(trip("C", "2026-12-22"), trip("B", "2026-12-20"), trip("A", "2026-12-22")).byDay()
        assertEquals(listOf("C", "A"), days[day("2026-12-22")]?.map { it.code })
        assertEquals(2, days.size)
    }

    @Test
    fun `the calendar reaches from the first trip to the last one or to now`() {
        val today = day("2026-12-23")
        assertEquals(YearMonth.of(2026, 10)..YearMonth.of(2026, 12), setOf(day("2026-10-31"), day("2026-11-02")).months(today))
        assertEquals("a trip ahead", YearMonth.of(2026, 12)..YearMonth.of(2027, 1), setOf(day("2027-01-02")).months(today))
    }

    @Test
    fun `turned to a month it shows the last trip there`() {
        val days = setOf(day("2026-12-05"), day("2026-12-20"), day("2026-10-03"))
        assertEquals(day("2026-12-20"), days.lastIn(YearMonth.of(2026, 12)))
        assertNull(days.lastIn(YearMonth.of(2026, 11)))
    }

    @Test
    fun `a trip counts the stops of its course, and those visited only where nothing else is known`() {
        assertEquals(5, trip("A", "2026-12-24").copy(stops = 5).stopCount)
        assertEquals("kept before stops were", 4, trip("A", "2026-12-24").stopCount)
    }
}
