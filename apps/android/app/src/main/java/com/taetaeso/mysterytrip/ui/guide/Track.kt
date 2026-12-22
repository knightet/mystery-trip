package com.taetaeso.mysterytrip.ui.guide

import com.taetaeso.mysterytrip.data.model.RouteLeg
import com.taetaeso.mysterytrip.data.model.RouteMode
import com.taetaeso.mysterytrip.location.Position
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.roundToInt

enum class Side { LEFT, RIGHT, BACK }

/** The one thing to do next. [metres] is how far it is until then. */
sealed interface Cue {
    val metres: Int

    data class Turn(val side: Side, override val metres: Int, val number: Int) : Cue

    /** On foot to where [ride] starts. */
    data class WalkToStop(val ride: RouteLeg, override val metres: Int) : Cue

    /** At the stop, until the ride has clearly set off. */
    data class Board(val ride: RouteLeg) : Cue {
        override val metres get() = 0
    }

    data class Ride(val ride: RouteLeg, override val metres: Int) : Cue
    data class GetOff(val ride: RouteLeg, override val metres: Int) : Cue

    /** Nothing left but to walk to the end. */
    data class Finish(override val metres: Int) : Cue
}

/** @param along metres from the start of the way. @param off metres beside it */
data class Fix(val along: Double, val off: Double)

/**
 * A way as one line to move along, with the places where it turns. Only geometry: it knows neither the time nor
 * the name of what is at its end.
 *
 * @param streets whether the way follows streets. A straight guess has no turns, and nobody can stray from it
 */
class Track(given: List<RouteLeg>, val streets: Boolean = true) {

    val legs: List<RouteLeg> = given.mapIndexed { index, leg -> leg.joined(given.getOrNull(index - 1), given.getOrNull(index + 1)) }

    private class Point(val x: Double, val y: Double, val along: Double)
    private class Turning(val along: Double, val side: Side)

    private val origin = legs.firstNotNullOfOrNull { it.path.firstOrNull() } ?: listOf(0.0, 0.0)
    private val narrow = cos(Math.toRadians(origin[0]))
    private val points: List<Point>

    /** Where each leg begins and ends, in metres from the start. */
    private val spans: List<ClosedFloatingPointRange<Double>>
    private val turnings: List<Turning>

    val length: Double get() = points.lastOrNull()?.along ?: 0.0

    init {
        val line = mutableListOf<Point>()
        spans = legs.map { leg ->
            val from = line.lastOrNull()?.along ?: 0.0
            leg.path.forEach { (lat, lng) ->
                val x = x(lng)
                val y = y(lat)
                val last = line.lastOrNull()
                val step = if (last == null) 0.0 else hypot(x - last.x, y - last.y)
                if (last == null || step > 0) line += Point(x, y, (last?.along ?: 0.0) + step)
            }
            from..(line.lastOrNull()?.along ?: 0.0)
        }
        points = line
        turnings = if (streets) walks().flatMap(::turnsIn) else emptyList()
    }

    /**
     * Where [here] is on the way. A way may pass the same corner twice, so the piece near [before] wins over one far
     * ahead, and one ahead wins over one behind.
     */
    fun locate(here: Position, before: Double = 0.0): Fix? {
        val x = x(here.lng)
        val y = y(here.lat)
        if (points.size < 2) return null
        return points.zipWithNext { a, b ->
            val length = b.along - a.along
            val part = (((x - a.x) * (b.x - a.x) + (y - a.y) * (b.y - a.y)) / (length * length)).coerceIn(0.0, 1.0)
            Fix(a.along + part * length, hypot(x - a.x - part * (b.x - a.x), y - a.y - part * (b.y - a.y)))
        }.minBy { fix ->
            val ahead = fix.along - before
            fix.off + if (ahead >= 0) (ahead - NEARBY).coerceAtLeast(0.0) * 0.1 else -ahead * 0.5
        }
    }

    /** The leg being followed at [along]. Whoever has all but finished one is on the next. */
    fun legAt(along: Double): Int =
        spans.indexOfFirst { along < it.endInclusive - AT_STOP }.takeIf { it >= 0 } ?: legs.lastIndex

    fun cueAt(along: Double): Cue {
        val index = legAt(along)
        val leg = legs[index]
        val span = spans[index]
        if (leg.mode != RouteMode.WALK) {
            val left = span.endInclusive - along
            return when {
                along - span.start < SET_OFF -> Cue.Board(leg)
                left <= GET_READY -> Cue.GetOff(leg, left.metres())
                else -> Cue.Ride(leg, left.metres())
            }
        }
        val rideAhead = (index..legs.lastIndex).firstOrNull { legs[it].mode != RouteMode.WALK }
        val end = if (rideAhead == null) length else spans[rideAhead].start
        val next = turnings.indexOfFirst { it.along > along + TURNED && it.along < end }
        return when {
            next >= 0 -> Cue.Turn(turnings[next].side, (turnings[next].along - along).metres(), next)
            rideAhead != null -> Cue.WalkToStop(legs[rideAhead], (end - along).metres())
            else -> Cue.Finish((end - along).metres())
        }
    }

    /**
     * Which way the way goes at [along], in degrees from north, turning east. It looks a little ahead, so that a
     * line drawn in many short pieces does not make the answer jump about.
     */
    fun facingAt(along: Double): Double {
        if (points.size < 2) return 0.0
        val from = at(along.coerceIn(0.0, length))
        val to = at((along + FACING).coerceAtMost(length))
        // At the very end there is nothing ahead: the last piece still says which way the way came.
        if (to.along - from.along < 1) {
            val back = at((along - FACING).coerceAtLeast(0.0))
            return bearing(back, from)
        }
        return bearing(from, to)
    }

    private fun bearing(from: Point, to: Point) = (Math.toDegrees(atan2(to.x - from.x, to.y - from.y)) + 360) % 360

    fun metresLeft(along: Double): Int = (length - along).metres()

    fun minutesLeft(along: Double): Int {
        val index = legAt(along)
        val span = spans.getOrNull(index) ?: return 0
        val whole = span.endInclusive - span.start
        val part = if (whole > 0) ((span.endInclusive - along) / whole).coerceIn(0.0, 1.0) else 1.0
        return (legs[index].minutes * part + legs.drop(index + 1).sumOf { it.minutes }).roundToInt()
    }

    /** Too far beside the way for it to be the phone that is wrong. A bus may take another street than the one drawn. */
    fun strayed(fix: Fix, accuracy: Float): Boolean =
        streets && fix.off > accuracy + if (legs[legAt(fix.along)].mode == RouteMode.WALK) OFF_FOOT else OFF_RIDE

    /** Stretches on foot without a ride in between, from where to where. */
    private fun walks(): List<ClosedFloatingPointRange<Double>> {
        val found = mutableListOf<ClosedFloatingPointRange<Double>>()
        legs.forEachIndexed { index, leg ->
            if (leg.mode != RouteMode.WALK) return@forEachIndexed
            val onward = index > 0 && legs[index - 1].mode == RouteMode.WALK
            if (onward) found[found.lastIndex] = found.last().start..spans[index].endInclusive else found += spans[index]
        }
        return found
    }

    /** Corners of a walk. A bend drawn with many short pieces counts once, where it is sharpest. */
    private fun turnsIn(walk: ClosedFloatingPointRange<Double>): List<Turning> {
        val corners = points.filter { it.along > walk.start + APART / 2 && it.along < walk.endInclusive - APART / 2 }
            .map { corner ->
                val from = at((corner.along - LOOK).coerceAtLeast(walk.start))
                val to = at((corner.along + LOOK).coerceAtMost(walk.endInclusive))
                val before = atan2(corner.x - from.x, corner.y - from.y)
                val after = atan2(to.x - corner.x, to.y - corner.y)
                corner.along to Math.toDegrees((after - before + 3 * PI).mod(2 * PI) - PI)
            }
            .filter { (_, angle) -> abs(angle) >= CORNER }
        val kept = mutableListOf<Pair<Double, Double>>()
        corners.forEach { corner ->
            val last = kept.lastOrNull()
            when {
                last == null || corner.first - last.first > APART -> kept += corner
                abs(corner.second) > abs(last.second) -> kept[kept.lastIndex] = corner
            }
        }
        return kept.map { (along, angle) ->
            Turning(along, if (abs(angle) > ABOUT_TURN) Side.BACK else if (angle < 0) Side.LEFT else Side.RIGHT)
        }
    }

    private fun at(along: Double): Point {
        val next = points.indexOfFirst { it.along >= along }.coerceAtLeast(1)
        val a = points[next - 1]
        val b = points[next]
        val part = (along - a.along) / (b.along - a.along)
        return Point(a.x + part * (b.x - a.x), a.y + part * (b.y - a.y), along)
    }

    private fun x(lng: Double) = (lng - origin[1]) * narrow * DEGREE_M
    private fun y(lat: Double) = (lat - origin[0]) * DEGREE_M

    // All in metres, apart from the angles.
    private companion object {
        const val DEGREE_M = 111_195.0
        const val NEARBY = 100
        const val AT_STOP = 25
        const val SET_OFF = 80
        const val GET_READY = 400
        const val TURNED = 5
        const val OFF_FOOT = 40
        const val OFF_RIDE = 300
        const val LOOK = 20
        const val APART = 20
        const val CORNER = 45
        const val ABOUT_TURN = 150
        const val FACING = 30.0
    }
}

/** A leg that came without a line runs straight between its neighbours, so that nobody misses the ride. */
private fun RouteLeg.joined(before: RouteLeg?, after: RouteLeg?): RouteLeg =
    if (path.size > 1) this else copy(path = listOfNotNull(before?.path?.lastOrNull()) + path + listOfNotNull(after?.path?.firstOrNull()))

private fun Double.metres() = roundToInt().coerceAtLeast(0)
