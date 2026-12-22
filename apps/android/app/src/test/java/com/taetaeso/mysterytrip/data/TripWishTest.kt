package com.taetaeso.mysterytrip.data

import com.taetaeso.mysterytrip.data.TripWish.Problem
import com.taetaeso.mysterytrip.data.model.BasePlaces
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateRequest
import com.taetaeso.mysterytrip.data.model.MapPoint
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

    private fun sent(wish: TripWish) = wish.toRequest("ko", seed = null)

    @Test
    fun `a trip goes back to where it started unless another place is chosen`() {
        assertEquals("대전" to "대전", sent(wish).run { startRegion to endRegion })
        assertNull(sent(wish).startPoint)

        val home = Base("공주", "집", MapPoint(36.47, 127.14))
        val same = sent(wish.copy(start = home))
        assertEquals("공주" to "공주", same.startRegion to same.endRegion)
        assertEquals(36.47, same.endPoint!!.lat, 0.0)

        val other = sent(wish.copy(start = home, end = Base("대전")))
        assertEquals("공주" to "대전", other.startRegion to other.endRegion)
        assertNull("only the region was chosen", other.endPoint)
    }

    @Test
    fun `a place outside the regions cannot be chosen`() {
        val places = ContractJson.decodeFromString<BasePlaces>(Contracts.example("base_places")).places
        assertEquals(listOf("대전", "공주", null), places.map { Base.at(it)?.region })
    }

    @Test
    fun `where a trip starts is kept for that trip only and for no other`() {
        val bases = BaseMemory()
        bases.keep("A", Base("공주"), Base("대전"))
        bases.keep("A", start = Base("공주", "집"))
        assertEquals("집" to "대전", bases.start("A")?.name to bases.end("A")?.region)
        assertNull(bases.start("B"))
        bases.forget("B")
        bases.forget("A")
        assertNull(bases.start("A"))
    }
}
