package com.taetaeso.mysterytrip.ui.map

import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.TripSummary
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PinsTest {

    private val trip = ContractJson.decodeFromString<TripPublic>(Contracts.example("trip_public"))
    private val arrived = ContractJson.decodeFromString<ArriveResponse>(Contracts.example("arrive_response")).step
    private val summary = ContractJson.decodeFromString<TripSummary>(Contracts.example("trip_summary"))

    @Test
    fun `the place ahead is never on the map, even though its position is known`() {
        val ahead = trip.steps.filterIsInstance<TripStep.Open>().single().copy(lat = 36.1, lng = 127.1)
        val steps = trip.steps.map { if (it.seq == ahead.seq) ahead else it }
        assertTrue(trip.copy(steps = steps).pins.isEmpty())
    }

    @Test
    fun `the way leads from the last place visited to the one ahead`() {
        fun at(seq: Int, visited: Boolean) = arrived.copy(
            seq = seq, lat = 36.0 + seq, lng = 127.0 + seq, arrivedAt = arrived.arrivedAt.takeIf { visited },
        )
        val ahead = trip.steps.filterIsInstance<TripStep.Open>().single().copy(seq = 3, lat = 36.9, lng = 127.9)

        assertEquals(Way(37.0, 128.0, 36.9, 127.9), trip.copy(steps = listOf(at(1, true), at(2, false), ahead)).way)
        assertNull("nothing visited yet", trip.copy(steps = listOf(at(1, false), at(2, false), ahead)).way)
        assertNull("no position", trip.copy(steps = listOf(at(1, true), at(2, true), ahead.copy(lat = null))).way)
        assertNull("nothing ahead", trip.copy(steps = listOf(at(1, true), at(2, true))).way)
    }

    @Test
    fun `a dotted line starts and ends where the way does and has gaps`() {
        val way = Way(36.0, 127.0, 36.1, 127.1)
        val dashes = way.dashes(listOf(Pin(1, "", 36.0, 127.0, visited = true)))
        assertEquals(way.fromLat, dashes.first().fromLat, 1e-9)
        assertEquals(way.toLng, dashes.last().toLng, 1e-9)
        dashes.zipWithNext { one, next -> assertTrue(next.fromLat > one.toLat) }
    }

    @Test
    fun `a way that is short on the screen gets fewer dashes`() {
        val start = Pin(1, "", 36.0, 127.0, visited = true)
        val far = Pin(2, "", 37.0, 127.0, visited = true)
        val way = Way(36.0, 127.0, 36.1, 127.0)
        assertTrue(way.dashes(listOf(start, far)).size < way.dashes(listOf(start)).size)
        assertTrue("two places at one spot", Way(36.0, 127.0, 36.0, 127.0).dashes(listOf(start)).isEmpty())
    }

    @Test
    fun `a revealed place is on the map`() {
        val steps = trip.steps.map { if (it.seq == 1) arrived.copy(seq = 1, lat = 36.1, lng = 127.1) else it }
        assertEquals(listOf(Pin(1, arrived.name, 36.1, 127.1, visited = true)), trip.copy(steps = steps).pins)
    }

    @Test
    fun `a place without a position is left out`() {
        val steps = summary.steps.map { if (it.seq == 2) it.copy(lat = 36.1, lng = null) else it.copy(lat = 36.2, lng = 127.2) }
        assertEquals(listOf(1, 3), summary.copy(steps = steps).pins.map { it.seq })
    }

    @Test
    fun `places passed by are told apart from visited ones`() {
        val steps = summary.steps.map { it.copy(lat = 36.2, lng = 127.2) }
        val pins = summary.copy(steps = steps).pins
        assertEquals(summary.steps.sortedBy { it.seq }.map { it.arrivedAt != null }, pins.map { it.visited })
    }
}
