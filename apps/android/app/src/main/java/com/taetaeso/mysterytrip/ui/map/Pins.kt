package com.taetaeso.mysterytrip.ui.map

import com.taetaeso.mysterytrip.data.model.RevealMode
import com.taetaeso.mysterytrip.data.model.TripPublic
import com.taetaeso.mysterytrip.data.model.TripStep
import com.taetaeso.mysterytrip.data.model.TripSummary
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.roundToInt

/**
 * A place that may be on the map: its name is out already.
 * @param ahead the traveller is on the way there. Only on a trip that shows its places from the start: on any other
 * the open step has a position as well, but never becomes a pin
 */
data class Pin(val seq: Int, val name: String, val lat: Double, val lng: Double, val visited: Boolean, val ahead: Boolean = false)

/**
 * The name for the map, which cuts a long line short. What stands in brackets is left out, and a name in two
 * languages gets a line for each.
 */
val Pin.nameLines: List<String>
    get() = name.replace(BRACKETS, "").trim().ifEmpty { name }.split(" · ").flatMap { part ->
        part.split(" ").fold(emptyList()) { lines, word ->
            val longer = lines.lastOrNull()?.let { "$it $word" }
            if (longer != null && longer.width <= LINE_WIDTH) lines.dropLast(1) + longer else lines + word
        }
    }

private val BRACKETS = Regex(""" ?\([^)]*\)""")

/** A Korean letter is about twice as wide as a Latin one. */
private val String.width: Int get() = sumOf { if (it in '가'..'힣') 2L else 1L }.toInt()
private const val LINE_WIDTH = 20

/** The trip shows its places from the start, so the map has nothing to give away. */
val TripPublic.showsPlaces: Boolean get() = revealMode == RevealMode.FULL

val TripPublic.pins: List<Pin>
    get() = steps.mapNotNull {
        when (it) {
            is TripStep.Revealed -> pin(it.seq, it.name, it.lat, it.lng, visited = it.arrivedAt != null)
            is TripStep.Open -> if (showsPlaces && it.name != null) pin(it.seq, it.name, it.lat, it.lng, visited = false)?.copy(ahead = true) else null
            is TripStep.Locked -> null
        }
    }

/** The whole course: a place passed by looks like the others. */
val TripSummary.pins: List<Pin>
    get() = steps.sortedBy { it.seq }.mapNotNull { pin(it.seq, it.name, it.lat, it.lng, visited = true) }

/** Which way to go, and nothing more: the end of it has no name here. */
data class Way(val fromLat: Double, val fromLng: Double, val toLat: Double, val toLng: Double)

/** From the last place visited to the one ahead. Null on the way to the first one, as nothing says where that begins. */
val TripPublic.way: Way?
    get() {
        val from = pins.lastOrNull { it.visited } ?: return null
        val ahead = steps.filterIsInstance<TripStep.Open>().firstOrNull() ?: return null
        return Way(from.lat, from.lng, ahead.lat ?: return null, ahead.lng ?: return null)
    }

/**
 * The pieces of a dotted line, each as its two ends. The map shows all of [pins] at once, so a way that is short
 * next to the rest gets fewer dashes: they would run into each other on the screen.
 */
fun Way.dashes(pins: List<Pin>): List<Way> {
    // A degree of longitude is shorter than one of latitude.
    val narrow = cos(Math.toRadians(fromLat))
    val lats = pins.map { it.lat } + fromLat + toLat
    val lngs = pins.map { it.lng } + fromLng + toLng
    val shown = hypot(lats.max() - lats.min(), (lngs.max() - lngs.min()) * narrow)
    val length = hypot(toLat - fromLat, (toLng - fromLng) * narrow)
    if (length == 0.0) return emptyList()

    val count = (MOST_DASHES * length / shown).roundToInt().coerceAtLeast(FEWEST_DASHES)
    val pieces = 2.0 * count - 1
    fun lat(piece: Int) = fromLat + (toLat - fromLat) * piece / pieces
    fun lng(piece: Int) = fromLng + (toLng - fromLng) * piece / pieces
    return List(count) { Way(lat(2 * it), lng(2 * it), lat(2 * it + 1), lng(2 * it + 1)) }
}

private const val MOST_DASHES = 7
private const val FEWEST_DASHES = 3

private fun pin(seq: Int, name: String, lat: Double?, lng: Double?, visited: Boolean): Pin? =
    if (lat == null || lng == null) null else Pin(seq, name, lat, lng, visited)
