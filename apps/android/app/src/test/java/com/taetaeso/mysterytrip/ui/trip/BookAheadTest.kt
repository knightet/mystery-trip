package com.taetaeso.mysterytrip.ui.trip

import com.taetaeso.mysterytrip.R
import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.model.BookingSite
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.TripPublic
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class BookAheadTest {

    private val trip = ContractJson.decodeFromString<TripPublic>(Contracts.example("trip_public_rides"))

    @Test
    fun `the tickets there and the one home are listed in the order they are used`() {
        assertEquals(trip.ridesOut + trip.ridesHome, trip.tickets.map { it.ride })
        assertEquals(listOf(R.string.tickets_out, R.string.tickets_out, R.string.tickets_home), trip.tickets.map { it.way })
    }

    @Test
    fun `a ride the server says nothing about needs no ticket ahead`() {
        val city = trip.copy(outboundRides = trip.ridesOut.map { it.copy(bookingSites = null) })
        assertEquals(trip.ridesHome, city.tickets.map { it.ride })
        assertTrue(city.copy(returnRides = emptyList()).tickets.isEmpty())
    }

    @Test
    fun `a site from an older server has neither station names nor a filled in form`() {
        val site = ContractJson.decodeFromString<BookingSite>("""{"site_name": "코레일", "url": "https://www.korail.com/"}""")
        assertFalse(site.prefilled)
        assertNull(site.fromStation)
    }
}
