package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.TripWish.Problem
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

class TripWishTest {

    private val morning = LocalDateTime.of(2026, 12, 28, 8, 0)
    private val wish = TripWish.startingFrom(morning)

    @Test
    fun `starts today in the morning and tomorrow once the usual departure has passed`() {
        assertEquals(LocalDate.of(2026, 12, 28), wish.date)
        assertEquals(LocalDate.of(2026, 12, 29), TripWish.startingFrom(morning.withHour(9).withMinute(30)).date)
        assertNull(TripWish.startingFrom(morning.withHour(23)).problem(morning.withHour(23)))
    }

    @Test
    fun `a wish with nobody in it cannot be sent`() {
        assertEquals(Problem.NOBODY, wish.copy(men = 0, women = 0).problem(morning))
        assertNull(wish.copy(men = 0, women = 1).problem(morning))
    }

    @Test
    fun `coming back must be later than leaving`() {
        assertEquals(Problem.RETURNS_BEFORE_LEAVING, wish.copy(returnAt = LocalTime.of(9, 0)).problem(morning))
        assertEquals(Problem.RETURNS_BEFORE_LEAVING, wish.copy(returnAt = wish.departAt).problem(morning))
    }

    @Test
    fun `leaving earlier than now is refused today but fine tomorrow`() {
        val noon = morning.withHour(12)
        assertEquals(Problem.ALREADY_PAST, wish.problem(noon))
        assertNull(wish.copy(date = wish.date.plusDays(1)).problem(noon))
    }

    @Test
    fun `the request says Korean time and has the fields of the contract`() {
        val sent = ContractJson.encodeToString(GenerateRequest.serializer(), wish.toRequest("ko", seed = null))

        assertTrue(sent, "\"trip_date\":\"2026-12-28\"" in sent)
        assertTrue(sent, "\"depart_after\":\"2026-12-28T09:30:00+09:00\"" in sent)
        assertTrue(sent, "\"return_by\":\"2026-12-28T19:00:00+09:00\"" in sent)
        assertTrue(sent, "\"male_count\":1" in sent)
        assertTrue(sent, "\"budget_per_person\":40000" in sent)
    }
}
