package com.taetaeso.mysterytrip.ui.guide

import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.location.Position
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.cos

/** Metres east and north of a corner in Daejeon. */
internal fun spot(east: Int, north: Int) =
    listOf(36.35 + north / 111_195.0, 127.38 + east / (111_195.0 * cos(Math.toRadians(36.35))))

internal fun seen(east: Int, north: Int, accuracy: Float = 10f) = spot(east, north).let { (lat, lng) -> Position(lat, lng, accuracy) }

internal fun walk(vararg spots: Pair<Int, Int>, minutes: Int = 5) =
    RouteLeg(RouteMode.WALK, minutes, 0, path = spots.map { (east, north) -> spot(east, north) })

internal fun bus(vararg spots: Pair<Int, Int>, minutes: Int = 10) =
    RouteLeg(RouteMode.BUS, minutes, 0, line = "604", boardStop = "구성삼거리", stops = 9, path = spots.map { (east, north) -> spot(east, north) })

class TrackTest {

    private val north = 0 to 0
    private val corner = 0 to 300
    private fun Track.cueFrom(east: Int, north: Int, before: Double = 0.0) = cueAt(locate(seen(east, north), before)!!.along)

    @Test
    fun `a corner is told as left or right, with the metres until then`() {
        assertEquals(Cue.Turn(Side.RIGHT, 300, 0), Track(listOf(walk(north, corner, 200 to 300))).cueAt(0.0))
        assertEquals(Cue.Turn(Side.LEFT, 100, 0), Track(listOf(walk(north, corner, -200 to 300))).cueFrom(3, 200))
        assertEquals(Cue.Turn(Side.BACK, 300, 0), Track(listOf(walk(north, corner, 3 to 0))).cueAt(0.0))
    }

    @Test
    fun `the map faces the way ahead, which turns at the corner`() {
        val track = Track(listOf(walk(north, corner, 200 to 300)))
        assertEquals("north first", 0.0, track.facingAt(100.0), 1.0)
        assertEquals("east after the corner", 90.0, track.facingAt(400.0), 1.0)
        assertEquals("at the end, the way it came", 90.0, track.facingAt(track.length), 1.0)
        assertEquals("west and south are whole turns, not below nothing", 225.0, Track(listOf(walk(north, -200 to -200))).facingAt(50.0), 1.0)
    }

    @Test
    fun `past the corner the next thing comes up`() {
        val track = Track(listOf(walk(north, corner, 200 to 300, 200 to 600)))
        assertEquals(Cue.Turn(Side.LEFT, 150, 1), track.cueFrom(50, 300))
        assertEquals(Cue.Finish(200), track.cueFrom(200, 400, before = 500.0))
    }

    @Test
    fun `a street that winds a little has no turns, and a bend in small pieces has one`() {
        val winding = Track(listOf(walk(0 to 0, 10 to 100, 0 to 200, 12 to 300, 5 to 400)))
        assertEquals(Cue.Finish(winding.metresLeft(0.0)), winding.cueAt(0.0))
        val bend = Track(listOf(walk(0 to 0, 0 to 200, 3 to 208, 9 to 214, 17 to 217, 200 to 217)))
        assertTrue((bend.cueAt(0.0) as Cue.Turn).side == Side.RIGHT)
        assertTrue(bend.cueAt(230.0) is Cue.Finish)
    }

    @Test
    fun `a ride goes from the walk to the stop until getting off`() {
        val track = Track(listOf(walk(0 to 0, 0 to 200), bus(0 to 200, 0 to 3200), walk(0 to 3200, 0 to 3300)))
        val ride = track.legs[1]
        assertEquals(Cue.WalkToStop(ride, 200), track.cueAt(0.0))
        assertEquals("a few steps away counts as there", Cue.Board(ride), track.cueAt(180.0))
        assertEquals("still waiting", Cue.Board(ride), track.cueAt(230.0))
        assertEquals(Cue.Ride(ride, 2700), track.cueAt(500.0))
        assertEquals(Cue.GetOff(ride, 300), track.cueAt(2900.0))
        assertEquals(Cue.Finish(100), track.cueAt(3200.0))
    }

    @Test
    fun `a ride without a line of its own is not left out`() {
        val track = Track(listOf(walk(0 to 0, 0 to 200), bus(), walk(0 to 3200, 0 to 3300)))
        assertTrue(track.cueAt(0.0) is Cue.WalkToStop)
        assertTrue(track.cueAt(1000.0) is Cue.Ride)
    }

    @Test
    fun `where the way crosses itself it goes on from where the traveller was`() {
        val loop = Track(listOf(walk(0 to 0, 0 to 400, 200 to 400, 200 to 200, -200 to 200)))
        assertEquals(200.0, loop.locate(seen(0, 200))!!.along, 1.0)
        assertEquals(1000.0, loop.locate(seen(0, 200), before = 960.0)!!.along, 1.0)
    }

    @Test
    fun `after a gap it catches up far ahead`() {
        val track = Track(listOf(walk(0 to 0, 0 to 200), bus(0 to 200, 0 to 9200)))
        assertEquals(7000.0, track.locate(seen(0, 7000), before = 300.0)!!.along, 1.0)
    }

    @Test
    fun `beside the way is only strayed when it cannot be the phone`() {
        val track = Track(listOf(walk(0 to 0, 0 to 500), bus(0 to 500, 0 to 3000)))
        fun strayed(east: Int, north: Int, accuracy: Float) = track.strayed(track.locate(seen(east, north))!!, accuracy)
        assertFalse(strayed(30, 200, 10f))
        assertTrue(strayed(60, 200, 10f))
        assertFalse(strayed(60, 200, 30f))
        assertFalse("a bus may take the street next to it", strayed(200, 2000, 10f))
        assertFalse(Track(track.legs, streets = false).strayed(Fix(0.0, 900.0), 10f))
    }

    @Test
    fun `the time left shrinks along the way`() {
        val track = Track(listOf(walk(0 to 0, 0 to 500, minutes = 8), bus(0 to 500, 0 to 3000, minutes = 10)))
        assertEquals(18, track.minutesLeft(0.0))
        assertEquals(14, track.minutesLeft(250.0))
        assertEquals(5, track.minutesLeft(1750.0))
        assertEquals(0, track.minutesLeft(3000.0))
        assertEquals(1250, track.metresLeft(1750.0))
    }
}
