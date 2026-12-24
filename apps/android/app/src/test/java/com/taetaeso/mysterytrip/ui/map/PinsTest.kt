package com.taetaeso.mysterytrip.ui.map

import com.taetaeso.mysterytrip.data.Contracts
import com.taetaeso.mysterytrip.data.model.ArriveResponse
import com.taetaeso.mysterytrip.data.model.ContractJson
import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.StepRoute
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.TripSummary
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PinsTest {

    private val trip = ContractJson.decodeFromString<TripPublic>(Contracts.example("trip_public"))
    private val arrived = ContractJson.decodeFromString<ArriveResponse>(Contracts.example("arrive_response")).step
    private val summary = ContractJson.decodeFromString<TripSummary>(Contracts.example("trip_summary"))

    @Test
    fun `a secret place ahead is never on the map, even though its position is known`() {
        listOf(RevealMode.PARTIAL, RevealMode.RANDOM).forEach { mode ->
            assertTrue("$mode", headingTo(name = null).copy(revealMode = mode).pins.isEmpty())
            assertTrue("$mode, with a name that should not be there", headingTo("비밀").copy(revealMode = mode).pins.isEmpty())
            assertFalse("$mode names no shops", trip.copy(revealMode = mode).showsPlaces)
        }
    }

    @Test
    fun `there is one mark for where to go, without a name while the place is a secret`() {
        val route = Lines(ahead = listOf(Stretch(listOf(Spot(36.0, 127.0), Spot(36.1, 127.1)), onFoot = false), Stretch(listOf(Spot(36.2, 127.2)), onFoot = true)))
        assertEquals(Spot(36.2, 127.2), route.bareGoal(emptyList()))
        assertEquals(Spot(37.0, 128.0), Lines(dotted = Way(36.0, 127.0, 37.0, 128.0)).bareGoal(emptyList()))
        assertNull("nothing leads anywhere, so nothing is marked", Lines().bareGoal(emptyList()))
        val shown = Pin(2, "성심당", 36.2, 127.2, visited = false, ahead = true)
        assertNull("the place has its own pin", route.bareGoal(listOf(shown)))
        assertEquals("one behind is no goal", Spot(36.2, 127.2), route.bareGoal(listOf(shown.copy(visited = true, ahead = false))))
    }

    @Test
    fun `a long name takes several short lines on the map`() {
        fun lines(name: String) = Pin(1, name, 36.0, 127.0, visited = false).nameLines
        assertEquals(listOf("성심당 본점"), lines("성심당 본점"))
        assertEquals(listOf("Magoksa Temple", "마곡사"), lines("Magoksa Temple · 마곡사"))
        assertEquals(listOf("Gudeurae Dolssambap", "구드래돌쌈밥"), lines("Gudeurae Dolssambap (Rice & Leaf Wraps) · 구드래돌쌈밥"))
        assertEquals(listOf("Buyeo National", "Museum", "국립부여박물관"), lines("Buyeo National Museum · 국립부여박물관"))
        assertEquals("nothing but brackets", listOf("(공원)"), lines("(공원)"))
    }

    @Test
    fun `a trip that shows its places marks the one ahead`() {
        val full = headingTo("성심당 본점").copy(revealMode = RevealMode.FULL)
        val seq = full.steps.filterIsInstance<TripStep.Open>().single().seq
        assertEquals(listOf(Pin(seq, "성심당 본점", 36.1, 127.1, visited = false, ahead = true)), full.pins)
        assertTrue(full.showsPlaces)
        assertTrue("not walked to yet", full.pins.lines() == Lines())
        assertNull("nor where the way begins", full.way)
        assertTrue("no name came", headingTo(name = null).copy(revealMode = RevealMode.FULL).pins.isEmpty())
    }

    private fun headingTo(name: String?): TripPublic {
        val ahead = trip.steps.filterIsInstance<TripStep.Open>().single().copy(lat = 36.1, lng = 127.1, name = name)
        return trip.copy(steps = trip.steps.map { if (it.seq == ahead.seq) ahead else it })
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
    fun `the way ahead follows the route, and the direction is only shown without one`() {
        val route = ContractJson.decodeFromString<StepRoute>(Contracts.example("step_route"))
        val here = arrived.copy(seq = 1, lat = 36.3277, lng = 127.4273)
        val ahead = trip.steps.filterIsInstance<TripStep.Open>().single().copy(seq = 2, lat = 36.367, lng = 127.386)
        val now = trip.copy(steps = listOf(here, ahead))

        val lines = now.lines(mapOf(2 to route))
        assertEquals(listOf(true, false, true), lines.ahead.map { it.onFoot })
        assertEquals(Spot(36.32771, 127.42733), lines.ahead.first().spots.first())
        assertNull(lines.dotted)
        val secret = now.copy(revealMode = RevealMode.PARTIAL)
        assertEquals("the end of the route gets no pin while it is a secret", listOf(1), secret.pins.map { it.seq })
        assertEquals("nor does the route change", lines, secret.lines(mapOf(2 to route)))

        val fromHere = route.copy(legs = route.legs.takeLast(1))
        assertEquals("asked for, so it goes first", 1, now.lines(mapOf(2 to route), fromHere).ahead.size)
        assertEquals("none from here", 3, now.lines(mapOf(2 to route), fromHere.copy(available = false, legs = emptyList())).ahead.size)

        assertEquals(Lines(dotted = now.way), now.lines(emptyMap()))
        assertEquals("an estimate is no route", Lines(dotted = now.way), now.lines(mapOf(2 to route.copy(provider = "ESTIMATE"))))
    }

    @Test
    fun `the way walked keeps to the route where it is known`() {
        fun at(seq: Int, visited: Boolean = true) = Pin(seq, "", 36.0 + seq, 127.0, visited)
        val route = ContractJson.decodeFromString<StepRoute>(Contracts.example("step_route"))
        val points = route.legs.flatMap { it.path }.map { (lat, lng) -> Spot(lat, lng) }

        val pins = listOf(at(1), at(2), at(3, visited = false), at(4))
        val lines = pins.lines(mapOf(2 to route))
        assertEquals(listOf(listOf(Spot(37.0, 127.0)) + points + Spot(38.0, 127.0)), lines.walked)
        assertEquals("not known, so only the order", listOf(Way(38.0, 127.0, 40.0, 127.0)), lines.order)
        assertTrue("a guess is not the way", pins.lines(mapOf(2 to route.copy(provider = "ESTIMATE"))).walked.isEmpty())
        assertEquals("one place is no way", Lines(), listOf(at(1)).lines())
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
    fun `at the end a place passed by looks like the others`() {
        val steps = summary.steps.mapIndexed { i, it -> it.copy(lat = 36.2, lng = 127.2, arrivedAt = it.arrivedAt.takeIf { i > 0 }) }
        val pins = summary.copy(steps = steps).pins
        assertEquals(summary.steps.size, pins.size)
        assertTrue(pins.all { it.visited })
    }

    @Test
    fun `at the end the course goes on past a place passed by, without claiming the way`() {
        val route = ContractJson.decodeFromString<StepRoute>(Contracts.example("step_route"))
        val step = summary.steps.first()
        fun end(vararg visited: Boolean) = summary.copy(
            steps = visited.mapIndexed { i, there ->
                step.copy(seq = i + 1, lat = 37.0 + i, lng = 127.0, arrivedAt = arrived.arrivedAt.takeIf { there })
            },
        )
        val routes = mapOf(2 to route, 3 to route)

        assertEquals("all visited", 2, end(true, true, true).lines(routes).walked.size)
        val passed = end(true, false, true).lines(routes)
        assertTrue("the way to the third began at the first", passed.walked.isEmpty())
        assertEquals(listOf(Way(37.0, 127.0, 38.0, 127.0), Way(38.0, 127.0, 39.0, 127.0)), passed.order)
    }
}
