package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.GenerateResponse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BookAheadTest {

    private val cards = ContractJson.decodeFromString<GenerateResponse>(Contracts.example("generate_response_full")).cards

    @Test
    fun `a ride that can sell out is to be booked on the sites the server gives`() {
        val card = cards.first { it.bookingRecommended }
        assertEquals(card.outboundBus?.bookingSites, card.bookAhead())
        assertTrue(card.bookAhead().orEmpty().isNotEmpty())
    }

    @Test
    fun `a ride without sites is bought at the counter`() {
        val card = cards.first { it.bookingRecommended }
        val counter = card.copy(outboundBus = card.outboundBus?.copy(bookingSites = emptyList()))
        assertEquals(emptyList<Any>(), counter.bookAhead())
    }

    @Test
    fun `a trip inside Daejeon needs no booking`() {
        cards.filterNot { it.bookingRecommended }.forEach { assertNull(it.bookAhead()) }
        assertNull(cards.first { it.bookingRecommended }.copy(bookingRecommended = false).bookAhead())
    }
}
